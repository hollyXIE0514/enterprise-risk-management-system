"""Optional Python binding for the renderer's compile and eval commands."""
import os
import sys

# Do not import the adjacent renderer named typst.py.
if __name__ == "__main__":
    sys.path.pop(0)
    import typst

    args = sys.argv[1:]
    if args[0] == "compile":
        options = {}
        for flag, key in (("--pdf-standard", "pdf_standards"), ("--font-path", "font_paths")):
            if flag in args:
                options[key] = [args[args.index(flag) + 1]]
        if "SOURCE_DATE_EPOCH" in os.environ:
            options["timestamp"] = int(os.environ["SOURCE_DATE_EPOCH"])
        typst.compile(args[-2], output=args[-1], root=args[2], **options)
    elif args[0] == "eval":
        print(typst.eval(args[2], args[-1], format="json"))
    else:
        raise SystemExit("Unsupported Typst command")
