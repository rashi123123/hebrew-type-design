"""Legacy command names for projects created with the original CLI."""

import sys


def main(argv=None):
    """Accept the original CLI command names when resuming an older workflow."""
    import studio

    aliases = {"init": "new", "review": "inspect", "export": "package"}
    args = list(sys.argv[1:] if argv is None else argv)
    if args:
        args[0] = aliases.get(args[0], args[0])
    return studio.main(args)


if __name__ == "__main__":
    sys.exit(main())
