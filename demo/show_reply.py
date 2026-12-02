"""Print one reply from the chat API in a readable form. Used by `make check-chat`.

Reads from standard input: the JSON reply, then a last line "<http status> <seconds>".
"""

import json
import sys
import textwrap


def main() -> int:
    body, _, footer = sys.stdin.read().rpartition("\n")
    status_code, seconds = (footer.split() + ["?", "?"])[:2]
    if status_code != "200":
        print(f"The backend answered {status_code} after {seconds}s:\n{body[:300]}")
        return 1
    reply = json.loads(body)
    print(f"status: {reply['status']}   time: {float(seconds):.1f}s   sources: {len(reply['sources'])}\n")
    print(textwrap.fill(reply["answer"], width=96))
    for source in reply["sources"]:
        print(f"  - {source['title']}: {source['url']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
