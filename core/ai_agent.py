"""Minimal local agent entrypoint with review-gated model training."""
from skills.chat_engine import ChatEngine

try:
    from core.neural_brain import NeuralBrain
except ImportError:
    class NeuralBrain:
        def evaluate(self, command):
            return {
                "intent": "CHAT",
                "thought_chain": "[NeuralBrain] Söhbət rejimində təhlil edilir.",
            }


class AIAgent:
    def __init__(self, db=None, blocker=None, model_file="data/micro_llm_weights.json"):
        self.db = db
        self.blocker = blocker
        self.chat = ChatEngine(model_file=model_file)
        self.brain = NeuralBrain()

    def process_command(self, command):
        if not isinstance(command, str):
            raise TypeError("command must be a string")
        mind = self.brain.evaluate(command)
        thought_output = mind.get("thought_chain", "") + "\n" + "-" * 50
        normalized = command.lower().strip()

        if normalized.startswith("llm train") or normalized.startswith("öyrət llm"):
            prefix = "llm train" if normalized.startswith("llm train") else "öyrət llm"
            corpus = command[len(prefix):].strip()
            if not corpus:
                return (
                    f"{thought_output}\nPENDING_REVIEW: təlim mətni verilməyib. "
                    "Avtomatik nümunə ilə təlim aparılmadı."
                )
            result = self.chat.train_llm(corpus)
            return f"{thought_output}\n{result}"

        reply = self.chat.get_response(command)
        return f"{thought_output}\n{reply}"
