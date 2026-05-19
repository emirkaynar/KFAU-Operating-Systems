# SmartBin — Smart Recycle Bin with File Versioning

A Python tool that monitors a folder in real-time, stores versioned snapshots (deltas for text files, full copies for binary files), and supports rollback to any previous version.

## Quick Start

```bash
# Install dependencies
pip install -r requirements.txt

# Initialize SmartBin on a folder
python -m smartbin init ./demo_folder

# Start monitoring
python -m smartbin watch

# (In another terminal) View history
python -m smartbin log

# Rollback a file
python -m smartbin rollback myfile.txt --version 1

# Rollback entire folder
python -m smartbin rollback-all
```

## Commands

| Command | Description |
|---|---|
| `init <folder>` | Initialize monitoring on a folder |
| `watch` | Start real-time monitoring (Ctrl+C to stop) |
| `status` | Show tracked files and version count |
| `log [file]` | Show version history |
| `diff <file> [-v N]` | Show diff between version N and current |
| `rollback <file> [-v N]` | Restore a file to version N |
| `rollback-all [-t T]` | Restore all files to timestamp T |
