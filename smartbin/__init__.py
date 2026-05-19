"""
SmartBin — A smart recycle bin with file versioning and rollback.

Monitors a target folder for file changes and stores versioned
snapshots (deltas for text files, full copies for binary files)
in a hidden .smartbin directory. Supports rollback to any previous state.
"""

__version__ = "1.0.0"
