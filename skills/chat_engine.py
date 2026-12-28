"""Chat interface over the experimental local transition model."""
import random

from core.micro_llm import MicroLLM


class ChatEngine:
    def __init__(self, model_file="data/micro_llm_weights.json"):
        self.llm = MicroLLM(model_file=model_file)
        self.greetings = [
            "Salam! Bu gün hansı işi görək?",
            "Salam! RSE lokal söhbət rejimindədir.",
            "Vəleykum salam! İşə hazıram.",
        ]
        self.how_are_you = [
            "Sistem aktivdir; konkret tapşırığını gözləyirəm.",
            "Hazıram. Hansı məsələni araşdıraq?",
        ]

    def _auto_train_default_corpus(self):
        """Kept for compatibility; automatic unreviewed training is disabled."""
        return "Avtomatik təlim söndürülüb; korpus əvvəlcə insan tərəfindən yoxlanmalıdır."

    def train_llm(self, custom_text, *, reviewed_by=None, source_ref=None):
        if not reviewed_by or not source_ref:
            return (
                "PENDING_REVIEW: təlim aparılmadı və məlumat saxlanılmadı. "
                "Təlim üçün reviewer və mənbə sübutu tələb olunur."
            )
        return self.llm.train(
            custom_text, epochs=3, window_size=3,
            reviewed_by=reviewed_by, source_ref=source_ref,
        )

    def get_response(self, text):
        command = text.lower().strip()
        if any(word in command for word in ("salam", "privet", "hello", "hi")):
            return random.choice(self.greetings)
        if any(word in command for word in ("necəsən", "necesen", "keyf", "nə var nə yox")):
            return random.choice(self.how_are_you)
        reply = self.llm.generate(text, max_tokens=20, temperature=0.7)
        if reply and len(reply.split()) > 2 and self.llm.is_trained:
            return f"[Eksperimental lokal model]: {reply}"
        return "Səni dinləyirəm. Bu eksperimental model yoxlanmış bilik bazası ilə məhdudlaşır."
