"""
Main entry point for the Rent Calculator application.
Allows running the CLI application, batch demo, or launching the Streamlit Web UI.
"""

import sys
import subprocess
from pathlib import Path


def show_help():
    print("""
===================================================================
🏡 Rent Calculator - Flatmate Rent & Shared Living Expense System
===================================================================

Usage:
  python main.py [command]

Commands:
  web              Launch the interactive Streamlit Web Dashboard
  cli              Run the interactive Rich Console wizard
  demo             Run sample scenario calculation & print results
  test             Run the unit test suite
  help             Show this help screen

Examples:
  python main.py web
  python main.py demo
  python main.py cli
""")


def main():
    if len(sys.argv) < 2:
        # Default: if run with no args, provide options or run CLI
        show_help()
        choice = input("Enter command to run (web/cli/demo/test) [default: cli]: ").strip().lower()
        if not choice:
            choice = "cli"
    else:
        choice = sys.argv[1].lower()

    if choice == "web":
        print("Launching Streamlit Web Dashboard (http://localhost:8501)...")
        app_path = Path(__file__).parent / "app.py"
        subprocess.run([sys.executable, "-m", "streamlit", "run", str(app_path)])
    elif choice == "cli":
        from rent_calculator.cli import main as cli_main
        cli_main()
    elif choice == "demo":
        from rent_calculator.cli import run_demo
        run_demo()
    elif choice == "test":
        subprocess.run([sys.executable, "-m", "unittest", "discover", "tests"])
    elif choice in ("help", "--help", "-h"):
        show_help()
    else:
        # Check if argument is a JSON file
        if Path(choice).exists():
            from rent_calculator.cli import load_and_run_file
            load_and_run_file(choice)
        else:
            print(f"Unknown command: '{choice}'")
            show_help()


if __name__ == "__main__":
    main()
