"""Ask the local model to choose the important lines in two short scripts, and time it.
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.ai.ollama import OllamaProvider

SCRIPTS = {
    "story": ["Hello everyone, and welcome to my channel.", "So as you can see, I am sitting at my desk today.",
              "Last year I lost my job and all my savings.", "Then I tried one simple habit.",
              "I wrote down three goals every morning.", "Within six months I doubled my income.",
              "Anyway, the weather is nice today.", "Please like and subscribe."],
    "cooking": ["Hi guys, it's me again.", "Today we are making rice.", "Most people ruin it by lifting the lid.",
                "I bought this pot at the market.", "Take two cups of water for each cup of rice.",
                "Never stir it, or it turns to glue.", "Okay, let me move the camera.", "See you next time."],
}
o = OllamaProvider()
if not o.available():
    sys.exit(f"{o.model} is not ready. Is Ollama running?")
for name, lines in SCRIPTS.items():
    t = time.perf_counter()
    picks = o.pick(lines)
    print(f"{name}: {time.perf_counter() - t:.1f}s", [lines[i] for i in picks])
