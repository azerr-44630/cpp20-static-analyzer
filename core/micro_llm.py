"""Small local token-transition model with reviewed-training and file-integrity gates.

This is an experimental n-gram/transition model, not a transformer or general LLM.
"""
from __future__ import annotations

import json
import math
import os
import random
import stat
import tempfile
import time
from pathlib import Path


MAX_CORPUS_BYTES = 1_000_000
MAX_MODEL_BYTES = 10_000_000
MAX_VOCAB_SIZE = 50_000
MAX_CONTEXTS = 200_000
MAX_WEIGHT_ENTRIES = 1_000_000
SPECIAL_TOKENS = {"<PAD>": 0, "<UNK>": 1, "<BOS>": 2, "<EOS>": 3}


class SimpleTokenizer:
    def __init__(self):
        self.word2idx = dict(SPECIAL_TOKENS)
        self.idx2word = {value: key for key, value in SPECIAL_TOKENS.items()}
        self.vocab_size = len(SPECIAL_TOKENS)

    @staticmethod
    def _tokenize(text):
        return [
            token.strip(".,!?\"'()[]{}").lower()
            for token in text.split()
            if token.strip(".,!?\"'()[]{}")
        ]

    def fit_text(self, text):
        for word in self._tokenize(text):
            if word not in self.word2idx and self.vocab_size < MAX_VOCAB_SIZE:
                index = self.vocab_size
                self.word2idx[word] = index
                self.idx2word[index] = word
                self.vocab_size += 1

    def encode(self, text):
        return [self.word2idx.get(word, 1) for word in self._tokenize(text)]

    def decode(self, tokens):
        return " ".join(
            self.idx2word[token]
            for token in tokens
            if token in self.idx2word and token not in {0, 1, 2, 3}
        )


class MicroLLM:
    """Offline experimental transition model; corpus training requires review provenance."""

    def __init__(self, model_file="data/micro_llm_weights.json"):
        self.tokenizer = SimpleTokenizer()
        self.weights = {}
        self.training_provenance = []
        self.model_file = Path(model_file)
        self.is_trained = False
        self.load_model()

    def train(self, corpus_text, epochs=3, window_size=3, *, reviewed_by=None, source_ref=None):
        if not isinstance(reviewed_by, str) or not reviewed_by.strip():
            raise PermissionError("Training requires an identified human reviewer.")
        if not isinstance(source_ref, str) or not source_ref.strip():
            raise PermissionError("Training requires a source/evidence reference.")
        if len(reviewed_by) > 120 or len(source_ref) > 512:
            raise ValueError("Reviewer or source reference exceeds its length limit.")
        if not isinstance(corpus_text, str) or not corpus_text.strip():
            return "Təlim üçün mətn boşdur."
        if len(corpus_text.encode("utf-8")) > MAX_CORPUS_BYTES:
            raise ValueError("Training corpus exceeds the 1 MB limit.")
        if not isinstance(epochs, int) or not 1 <= epochs <= 5:
            raise ValueError("epochs must be between 1 and 5")
        if not isinstance(window_size, int) or not 1 <= window_size <= 5:
            raise ValueError("window_size must be between 1 and 5")

        previous_tokenizer, previous_weights, previous_trained = (
            self.tokenizer, self.weights, self.is_trained
        )
        previous_provenance = list(self.training_provenance)
        candidate_tokenizer = SimpleTokenizer()
        candidate_tokenizer.word2idx = dict(previous_tokenizer.word2idx)
        candidate_tokenizer.idx2word = dict(previous_tokenizer.idx2word)
        candidate_tokenizer.vocab_size = previous_tokenizer.vocab_size
        candidate_weights = {key: dict(value) for key, value in previous_weights.items()}
        self.tokenizer = candidate_tokenizer
        self.weights = candidate_weights
        try:
            self.tokenizer.fit_text(corpus_text)
            tokens = self.tokenizer.encode(corpus_text)
            if len(tokens) < 2:
                self.tokenizer, self.weights, self.is_trained = (
                    previous_tokenizer, previous_weights, previous_trained
                )
                return "Təlim üçün ən azı iki token lazımdır."
            if len(tokens) > 100_000:
                raise ValueError("Token count exceeds the 100,000 token limit.")

            for _ in range(epochs):
                for index in range(len(tokens) - 1):
                    context_length = min(index + 1, window_size)
                    context = tuple(tokens[index - context_length + 1:index + 1])
                    target = str(tokens[index + 1])
                    key = ",".join(map(str, context))
                    next_counts = self.weights.setdefault(key, {})
                    next_counts[target] = next_counts.get(target, 0) + 1
                    if len(self.weights) > MAX_CONTEXTS:
                        raise ValueError("Model context count exceeds its safety limit.")
            self.is_trained = bool(self.weights)
            self.training_provenance.append({
                "reviewed_by": reviewed_by.strip(),
                "source_ref": source_ref.strip(),
                "reviewed_at": time.time(),
            })
            self.save_model()
        except Exception:
            self.tokenizer, self.weights, self.is_trained = (
                previous_tokenizer, previous_weights, previous_trained
            )
            self.training_provenance = previous_provenance
            raise
        return (
            f"Yoxlanmış korpus təlim edildi; reviewer={reviewed_by.strip()}, "
            f"source={source_ref.strip()}, vocab={self.tokenizer.vocab_size}."
        )

    @staticmethod
    def _validate_model(data):
        if not isinstance(data, dict) or set(data) != {"word2idx", "idx2word", "vocab_size", "weights", "training_provenance"}:
            raise ValueError("Invalid model document shape")
        word2idx = data["word2idx"]
        idx2word_raw = data["idx2word"]
        vocab_size = data["vocab_size"]
        weights = data["weights"]
        provenance = data["training_provenance"]
        if not isinstance(word2idx, dict) or not isinstance(idx2word_raw, dict):
            raise ValueError("Invalid vocabulary")
        if not isinstance(vocab_size, int) or not 4 <= vocab_size <= MAX_VOCAB_SIZE:
            raise ValueError("Invalid vocabulary size")
        if len(word2idx) != vocab_size or len(idx2word_raw) != vocab_size:
            raise ValueError("Vocabulary size mismatch")
        idx2word = {}
        for key, value in idx2word_raw.items():
            try:
                index = int(key)
            except (TypeError, ValueError) as exc:
                raise ValueError("Invalid token index") from exc
            if not isinstance(value, str) or len(value) > 128 or not 0 <= index < vocab_size:
                raise ValueError("Invalid token value")
            idx2word[index] = value
        if set(idx2word) != set(range(vocab_size)):
            raise ValueError("Vocabulary indices are not contiguous")
        for token, index in word2idx.items():
            if not isinstance(token, str) or len(token) > 128 or not isinstance(index, int):
                raise ValueError("Invalid token mapping")
            if type(index) is not int or not 0 <= index < vocab_size or idx2word.get(index) != token:
                raise ValueError("Inconsistent token mapping")
        if any(word2idx.get(token) != index for token, index in SPECIAL_TOKENS.items()):
            raise ValueError("Special tokens are missing or altered")
        if not isinstance(provenance, list) or not 1 <= len(provenance) <= 100:
            raise ValueError("Model has no reviewed training provenance")
        for record in provenance:
            if not isinstance(record, dict) or set(record) != {"reviewed_by", "source_ref", "reviewed_at"}:
                raise ValueError("Invalid training provenance record")
            if not isinstance(record["reviewed_by"], str) or not record["reviewed_by"].strip() or len(record["reviewed_by"]) > 120:
                raise ValueError("Invalid training reviewer")
            if not isinstance(record["source_ref"], str) or not record["source_ref"].strip() or len(record["source_ref"]) > 512:
                raise ValueError("Invalid training source reference")
            timestamp = record["reviewed_at"]
            if not isinstance(timestamp, (int, float)) or isinstance(timestamp, bool) or not math.isfinite(timestamp):
                raise ValueError("Invalid training review timestamp")
        if not isinstance(weights, dict) or len(weights) > MAX_CONTEXTS:
            raise ValueError("Invalid model weights")
        total_entries = 0
        for context, targets in weights.items():
            if not isinstance(context, str) or len(context) > 32 or not isinstance(targets, dict):
                raise ValueError("Invalid context entry")
            parts = context.split(",")
            if not 1 <= len(parts) <= 5:
                raise ValueError("Invalid context length")
            if any(not part.isdigit() or not 0 <= int(part) < vocab_size for part in parts):
                raise ValueError("Context contains an unknown token index")
            if len(targets) > 256:
                raise ValueError("Too many target tokens for one context")
            total_entries += len(targets)
            for token, count in targets.items():
                if not isinstance(token, str) or not token.isdigit() or not 0 <= int(token) < vocab_size:
                    raise ValueError("Invalid target token")
                if not isinstance(count, (int, float)) or isinstance(count, bool):
                    raise ValueError("Invalid transition count")
                if isinstance(count, int) and count.bit_length() > 20:
                    raise ValueError("Transition count outside bounds")
                if not math.isfinite(count) or not 0 < count <= 1_000_000:
                    raise ValueError("Transition count outside bounds")
        if total_entries > MAX_WEIGHT_ENTRIES:
            raise ValueError("Model contains too many transition entries")
        return word2idx, idx2word, vocab_size, weights, provenance

    def _reject_symlink_path(self):
        current = self.model_file
        while current != current.parent:
            if current.exists() and current.is_symlink():
                raise OSError("Model path and parent directories must not be symlinks")
            current = current.parent

    def save_model(self):
        self._reject_symlink_path()
        self.model_file.parent.mkdir(parents=True, exist_ok=True)
        if self.model_file.is_symlink():
            raise OSError("Model path must not be a symlink")
        data = {
            "word2idx": self.tokenizer.word2idx,
            "idx2word": {str(key): value for key, value in self.tokenizer.idx2word.items()},
            "vocab_size": self.tokenizer.vocab_size,
            "weights": self.weights,
            "training_provenance": self.training_provenance,
        }
        # Validate before writing and use an atomic, owner-only replacement.
        self._validate_model(data)
        fd, temp_name = tempfile.mkstemp(prefix=self.model_file.name + ".", suffix=".tmp", dir=self.model_file.parent)
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(data, handle, ensure_ascii=False, separators=(",", ":"))
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, self.model_file)
        except Exception:
            try:
                os.unlink(temp_name)
            except OSError:
                pass
            raise

    def load_model(self):
        self.tokenizer = SimpleTokenizer()
        self.weights = {}
        self.training_provenance = []
        self.is_trained = False
        try:
            self._reject_symlink_path()
            if self.model_file.is_symlink() or not self.model_file.exists():
                return
            flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
            descriptor = os.open(self.model_file, flags)
            with os.fdopen(descriptor, "r", encoding="utf-8") as handle:
                metadata = os.fstat(handle.fileno())
                if not stat.S_ISREG(metadata.st_mode) or metadata.st_size > MAX_MODEL_BYTES:
                    return
                data = json.load(handle)
            word2idx, idx2word, vocab_size, weights, provenance = self._validate_model(data)
            self.tokenizer.word2idx = word2idx
            self.tokenizer.idx2word = idx2word
            self.tokenizer.vocab_size = vocab_size
            self.weights = weights
            self.training_provenance = provenance
            self.is_trained = bool(weights)
        except (OSError, UnicodeError, json.JSONDecodeError, TypeError, ValueError, OverflowError):
            # Invalid/corrupt model files are ignored; no untrusted structure is executed.
            self.tokenizer = SimpleTokenizer()
            self.weights = {}
            self.training_provenance = []
            self.is_trained = False

    @staticmethod
    def _softmax_sample(logits_dict, temperature=0.7):
        items = [(int(token), float(count)) for token, count in logits_dict.items()]
        if not items:
            return None
        log_values = [math.log(count) / temperature for _, count in items]
        maximum = max(log_values)
        scaled = [math.exp(value - maximum) for value in log_values]
        total = sum(scaled)
        probabilities = [value / total for value in scaled]
        sample = random.random()
        cumulative = 0.0
        for (token, _), probability in zip(items, probabilities):
            cumulative += probability
            if sample <= cumulative:
                return token
        return items[-1][0]

    def generate(self, prompt, max_tokens=25, temperature=0.7):
        if not isinstance(prompt, str) or len(prompt) > 10_000:
            raise ValueError("Prompt must be a string of at most 10,000 characters")
        if not isinstance(max_tokens, int) or not 1 <= max_tokens <= 100:
            raise ValueError("max_tokens must be between 1 and 100")
        if not isinstance(temperature, (int, float)) or isinstance(temperature, bool):
            raise ValueError("temperature must be numeric")
        try:
            temperature = float(temperature)
        except (OverflowError, TypeError, ValueError) as exc:
            raise ValueError("temperature must be between 0.1 and 2.0") from exc
        if not math.isfinite(temperature) or not 0.1 <= temperature <= 2.0:
            raise ValueError("temperature must be between 0.1 and 2.0")
        if not self.weights:
            return "Micro-LLM hələ yoxlanmış korpusla təlim olunmayıb."

        tokens = self.tokenizer.encode(prompt)
        if not tokens or all(token == 1 for token in tokens):
            known = [index for index in self.tokenizer.idx2word if index > 3]
            if not known:
                return "Yaddaşda kifayət qədər söz yoxdur."
            tokens = [random.choice(known)]

        generated = list(tokens)
        for _ in range(max_tokens):
            context = tuple(generated[-3:])
            next_counts = None
            for length in range(len(context), 0, -1):
                key = ",".join(map(str, context[-length:]))
                if key in self.weights:
                    next_counts = self.weights[key]
                    break
            if not next_counts:
                break
            next_token = self._softmax_sample(next_counts, temperature=float(temperature))
            if next_token is None:
                break
            generated.append(next_token)
        result = self.tokenizer.decode(generated)
        return result or "Aydın cavab generasiya edilə bilmədi."
