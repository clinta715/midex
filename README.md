# Intelligent MIDI Library Manager

## Overview

This tool provides a powerful command-line interface to index, search, and manage large collections of MIDI files. It goes beyond simple file management by analyzing the musical content of each MIDI file, storing metadata like key signature, tempo, and a harmonic "fingerprint" in a centralized database. This enables advanced, content-aware searching and organization.

It also includes a powerful feature to automatically split multi-track MIDI files into single-track "stems" based on their track names, organizing them into categorized folders.

## Features

- **Fast Indexing**: Recursively scans directories and builds a searchable SQLite database of all MIDI files.
- **Musical Analysis**: For each file, it extracts:
    - Key Signature
    - Tempo (BPM)
    - A 12-point harmonic vector (pitch class histogram) for similarity analysis.
- **Duplicate Detection**: Finds all byte-for-byte identical files in your collection.
- **Advanced Search**: Queries the library based on filename, keywords, key signature, and tempo.
- **Similarity Search**: Finds musically similar files to a given MIDI file based on their harmonic content.
- **Automatic Stem Splitting**: Reads multi-track MIDI files and automatically splits them into single-track files (stems), which are then saved into categorized folders (e.g., `bass`, `piano`, `drums`).

## Setup

1.  Ensure you have Python 3 installed.
2.  Install the required libraries using pip:
    ```bash
    pip install -r requirements.txt
    ```

## Usage

The tool is split into two scripts: `midi_indexer.py` for building the database and `midi_extractor.py` for searching and managing it.

### 1. Indexing Your Library (`midi_indexer.py`)

First, you must index your main MIDI folder. This process can take time for very large collections, but you only need to do it once initially.

```bash
# Usage: python midi_indexer.py "/path/to/your/midi/folder"
python midi_indexer.py "E:\midi\The_Magic_of_MIDI\MIDI"
```

This creates a `midi_index.db` file in the project directory.

### 2. Searching and Managing (`midi_extractor.py`)

Once your library is indexed, you can use the extractor to perform various actions.

#### Get Statistics

To see a summary of your indexed collection (total files, top keys, average tempo):
```bash
python midi_extractor.py stats
```

#### Find Duplicates

To list all files that are exact copies of each other:
```bash
python midi_extractor.py duplicates
```

#### Search the Database

Search for files using a variety of filters.

- **By keyword:**
  ```bash
  python midi_extractor.py search --keyword bass
  ```
- **By key and tempo:**
  ```bash
  python midi_extractor.py search --key Cmaj --min-bpm 120 --max-bpm 125
  ```

#### Find Musically Similar Files

Find files that are harmonically similar to a specific file:
```bash
python midi_extractor.py similar "path/to/one/of/your/indexed/files.mid"
```

#### Split Multi-Track Files into Stems

This is the tool's most powerful organizational feature. It reads your source files and creates new, single-track MIDI files organized by instrument.

**First, perform a dry run** to see what the script will do without creating any files:
```bash
python midi_extractor.py extract
```

**To execute the splitting**, add the `--execute` flag:
```bash
python midi_extractor.py extract --execute
```

This will create new folders (`bass/`, `piano/`, etc.) in your project directory and save the new single-track MIDI files inside them.

**After splitting, re-run the indexer** on your project directory to add the newly created stems to your database:
```bash
python midi_indexer.py . 
```
