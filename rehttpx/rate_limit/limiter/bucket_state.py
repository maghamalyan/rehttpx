import time
from dataclasses import dataclass


@dataclass
class TokenBucketState:
    tokens: float = 0
    last_refill: float = 0

    def refill(self, rate: float, max_tokens: int):
        now = time.monotonic()
        elapsed = (now - self.last_refill) / 1000
        print(f"Elapsed time: {elapsed} seconds")
        if elapsed > 0:
            new_tokens = elapsed * rate
            self.tokens = min(float(max_tokens), self.tokens + float(new_tokens))
            self.last_refill = now
