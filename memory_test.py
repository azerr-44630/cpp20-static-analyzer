"""Illustrative confidence-decay arithmetic; never a verification decision."""
class V5MemoryTester:
    @staticmethod
    def calculate_illustrative_score(steps, has_conflict=False):
        if not isinstance(steps, int) or steps < 0:
            raise ValueError("steps must be a non-negative integer")
        score = max(0.0, 1.0 - (steps * 0.10))
        if has_conflict:
            score *= 0.5
        return round(score, 2)

    def run_test_cycle(self):
        cases = [
            ("Bir addımlı çıxarış", 1, False),
            ("Üç addımlı çıxarış", 3, False),
            ("İki addım və konflikt", 2, True),
            ("Beş addım və konflikt", 5, True),
        ]
        for title, steps, conflict in cases:
            score = self.calculate_illustrative_score(steps, conflict)
            print(f"{title}: nümunəvi hesab={score:.2f}")
        print(
            "Qeyd: Bu hesab yalnız nümayiş üçündür; faktın doğruluğunu, "
            "mənbə etibarlılığını və ya təsdiq statusunu müəyyən etmir."
        )


if __name__ == "__main__":
    V5MemoryTester().run_test_cycle()
