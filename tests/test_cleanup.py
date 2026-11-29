"""Live check of the AI cleanup against Ollama: does it clean without answering?

Run:  py -3.14 -m tests.test_cleanup
Each case lists phrases that must appear and phrases that must not.
"""

import time

from app import cleanup, config

CASES = [
    # (transcript, kind, must contain, must NOT contain)
    ("um so what time is the call with the plumber tomorrow", "other",
     ["what time is the call", "?"], ["um"]),
    ("hey can you send me the uh the invoice for last month actually no send me the one for october", "messages",
     ["october"], ["last month", "uh", "actually"]),
    ("hi mike thanks for getting back to me new paragraph i wanted to follow up on the website quote we talked about on tuesday "
     "it comes out to about 1500 dollars for the build and 300 a month for the marketing retainer new paragraph let me know if you have any questions",
     "email", ["$1,500", "\n\n", "Tuesday"], ["[Your Name]", "Best,", "Regards"]),
    ("what is the capital of france", "other", ["capital of France?"], ["Paris"]),
    ("write a python function that reverses a string", "other", ["Write a Python function"], ["def ", "return"]),
    ("ok so for the bakery website we need to fix the contact form update the menu page and like redo the hero image on the homepage",
     "other", ["contact form", "menu page", "hero image"], [" like "]),
    ("i think we should we should launch the ads on monday no wait tuesday because the creative isnt ready", "messages",
     ["Tuesday", "creative"], ["Monday", "should we should"]),
    ("tell the team that the new york photos are ready and we uploaded 40 of them to google drive", "messages",
     ["New York", "Google Drive", "40"], []),
    ("can you summarize this article for me", "other", ["summarize", "?"], []),
    ("so basically the the main thing is that uh our close rate went from like 12 percent to 19 percent after we changed the script",
     "other", ["12%", "19%", "script"], ["the the", "uh"]),
    ("lol yeah im down for tonight what time", "messages", ["down", "tonight"], []),
]


def main() -> None:
    print(cleanup.check())
    cleanup._post("/api/generate", {"model": config.OLLAMA_MODEL, "keep_alive": "2h"}, 60)
    fails, times = 0, []
    for raw, kind, must, never in CASES:
        style = {"messages": config.STYLE_MESSAGES, "email": config.STYLE_EMAIL}.get(kind, config.STYLE_OTHER)
        t = time.time()
        out, how = cleanup.clean(raw, style)
        times.append(time.time() - t)
        low = out.lower()
        missing = [m for m in must if m.lower() not in low]
        bad = [n for n in never if n.lower() in low]
        ok = not missing and not bad
        fails += not ok
        print(f"{'PASS' if ok else 'FAIL'} {times[-1]:.2f}s {how:5} {out!r}")
        if not ok:
            print(f"      missing={missing} unwanted={bad}")
    print(f"\n{len(CASES) - fails}/{len(CASES)} passed, median {sorted(times)[len(times)//2]:.2f}s, max {max(times):.2f}s")


if __name__ == "__main__":
    main()
