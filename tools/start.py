"""Compatibility launcher for the shared Hengyuan dashboard."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from fundamentals.dashboard import main

if __name__=="__main__":
    sys.argv[1:]=["--open"]
    main()
