import json
import sys

from archive import INPUT_CAP, OUTPUT_CAP, InvalidArchive, inspect


def main() -> None:
    try:
        payload = sys.stdin.buffer.read(INPUT_CAP + 1)
        if len(payload) > INPUT_CAP:
            raise InvalidArchive("archive_size_limit")
        output = json.dumps({"metadata": inspect(payload)}, ensure_ascii=True).encode()
        if len(output) > OUTPUT_CAP:
            raise InvalidArchive("inspection_output_limit")
    except InvalidArchive as error:
        output = json.dumps({"invalid": str(error)}).encode()
    sys.stdout.buffer.write(output)


if __name__ == "__main__":
    main()
