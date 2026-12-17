"""Run the SystemVerilog language server over stdin and stdout."""

from svls.server import main

if __name__ == "__main__":
    raise SystemExit(main())
