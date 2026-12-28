import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from brain.reasoning_engine import ReasoningEngine
from core.ai_agent import AIAgent
from core.micro_llm import MicroLLM
from skills.chat_engine import ChatEngine


class StubSkill:
    risk = "low"

    def __init__(self):
        self.calls = []

    def run(self, **kwargs):
        self.calls.append(kwargs)
        return "external result"


class ModelPoisoningAndPrivacyTests(unittest.TestCase):
    def test_training_requires_reviewer_and_source_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            model = MicroLLM(str(Path(directory) / "model.json"))
            with self.assertRaises(PermissionError):
                model.train("curated content", epochs=1)
            with self.assertRaises(PermissionError):
                model.train("curated content", epochs=1, reviewed_by="reviewer")
            self.assertFalse(model.is_trained)
            self.assertFalse(Path(model.model_file).exists())

    def test_reviewed_training_persists_atomically_and_reloads(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "model.json"
            model = MicroLLM(str(path))
            message = model.train(
                "salam təhlükəsizlik sistemi salam",
                epochs=1, reviewed_by="human-reviewer", source_ref="dataset://approved/1",
            )
            self.assertIn("human-reviewer", message)
            self.assertTrue(path.is_file())
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            loaded = MicroLLM(str(path))
            self.assertTrue(loaded.is_trained)
            self.assertEqual(loaded.tokenizer.word2idx, model.tokenizer.word2idx)

    def test_invalid_model_json_is_ignored_without_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "model.json"
            path.write_text(
                json.dumps({
                    "word2idx": {"<PAD>": 0, "<UNK>": 1, "<BOS>": 2, "<EOS>": 3},
                    "idx2word": {"0": "<PAD>", "1": "<UNK>", "2": "<BOS>", "3": "<EOS>"},
                    "vocab_size": 4,
                    "weights": {"__import__('os').system('id')": {"1": 1}},
                }),
                encoding="utf-8",
            )
            model = MicroLLM(str(path))
            self.assertFalse(model.is_trained)
            self.assertEqual(model.weights, {})


    def test_legacy_model_without_review_provenance_is_not_loaded(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "legacy.json"
            path.write_text(json.dumps({
                "word2idx": {"<PAD>": 0, "<UNK>": 1, "<BOS>": 2, "<EOS>": 3, "hello": 4},
                "idx2word": {"0": "<PAD>", "1": "<UNK>", "2": "<BOS>", "3": "<EOS>", "4": "hello"},
                "vocab_size": 5,
                "weights": {"4": {"4": 1}},
            }), encoding="utf-8")
            model = MicroLLM(str(path))
            self.assertFalse(model.is_trained)
            self.assertEqual(model.training_provenance, [])

    def test_oversized_and_symlink_model_files_are_ignored(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            oversized = root / "oversized.json"
            oversized.write_text(" " * 10_000_001, encoding="utf-8")
            self.assertFalse(MicroLLM(str(oversized)).is_trained)
            target = root / "target.json"
            target.write_text("{}", encoding="utf-8")
            link = root / "link.json"
            try:
                link.symlink_to(target)
            except OSError:
                self.skipTest("symlinks unavailable")
            self.assertFalse(MicroLLM(str(link)).is_trained)

    def test_failed_training_rolls_back_in_memory_state(self):
        with tempfile.TemporaryDirectory() as directory:
            model = MicroLLM(str(Path(directory) / "model.json"))
            with self.assertRaises(ValueError):
                model.train(
                    " ".join(f"t{i}" for i in range(100_001)),
                    epochs=1, reviewed_by="reviewer", source_ref="source://too-large",
                )
            self.assertFalse(model.is_trained)
            self.assertEqual(model.tokenizer.vocab_size, 4)
            self.assertEqual(model.weights, {})

    def test_generation_rejects_unbounded_parameters(self):
        with tempfile.TemporaryDirectory() as directory:
            model = MicroLLM(str(Path(directory) / "model.json"))
            for kwargs in ({"max_tokens": 0}, {"max_tokens": 1000}, {"temperature": 0}, {"temperature": float("nan")}):
                with self.subTest(kwargs=kwargs):
                    with self.assertRaises(ValueError):
                        model.generate("hello", **kwargs)

    def test_chat_engine_does_not_auto_train_or_persist_default_corpus(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "model.json"
            chat = ChatEngine(model_file=str(path))
            self.assertFalse(chat.llm.is_trained)
            self.assertFalse(path.exists())
            response = chat.train_llm("unreviewed user supplied corpus")
            self.assertIn("PENDING_REVIEW", response)
            self.assertFalse(path.exists())

    def test_ai_agent_training_command_does_not_supply_default_corpus(self):
        with tempfile.TemporaryDirectory() as directory:
            agent = AIAgent(model_file=str(Path(directory) / "model.json"))
            response = agent.process_command("llm train")
            self.assertIn("təlim mətni verilməyib", response)
            self.assertFalse(agent.chat.llm.is_trained)

    def test_generic_private_prompt_is_not_sent_to_web_search(self):
        stub = StubSkill()
        with patch("brain.reasoning_engine.load_skills", return_value={}), \
             patch("brain.reasoning_engine.ToolManager"):
            engine = ReasoningEngine(knowledge_engine=object())
            engine.skills = {"web_search": stub}
            steps, output = engine.generate_thought_trace("private project note 12345", {})
        self.assertEqual(stub.calls, [])
        self.assertIn("xarici axtarış aparılmadı", output.lower())
        self.assertIsNone(engine.last_skill_used)

    def test_explicit_search_phrase_allows_web_search(self):
        stub = StubSkill()
        with patch("brain.reasoning_engine.load_skills", return_value={}), \
             patch("brain.reasoning_engine.ToolManager"):
            engine = ReasoningEngine(knowledge_engine=object())
            engine.skills = {"web_search": stub}
            _, output = engine.generate_thought_trace("internetdə axtar C++20 memory safety", {})
        self.assertEqual(len(stub.calls), 1)
        self.assertIn("C++20 memory safety", stub.calls[0]["query"])
        self.assertEqual(output, "external result")


if __name__ == "__main__":
    unittest.main()
