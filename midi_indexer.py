import os
import sqlite3
import hashlib
import argparse
import mido
import json
from tqdm import tqdm

DB_NAME = 'midi_index.db'

# Helper for converting MIDI note number to key name
NOTE_NAMES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']

def get_file_hash(filepath):
    """Calculates the MD5 hash of a file."""
    hasher = hashlib.md5()
    try:
        with open(filepath, 'rb') as f:
            buf = f.read()
            hasher.update(buf)
        return hasher.hexdigest()
    except IOError:
        return None

def extract_keywords_from_path(filepath):
    """Extracts potential keywords from the file's path and name."""
    parts = filepath.lower().replace('\\', '/').split('/')
    relevant_parts = parts[-3:]
    keywords = set()
    for part in relevant_parts:
        part = part.replace('.mid', '').replace('.midi', '')
        for token in part.replace('_', ' ').replace('-', ' ').split():
            if token.isalpha() and len(token) > 2:
                keywords.add(token)
    return ','.join(sorted(list(keywords)))

def setup_database():
    """Sets up the database and table with new columns."""
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS midi_files (
        id INTEGER PRIMARY KEY,
        filepath TEXT NOT NULL UNIQUE,
        filename TEXT NOT NULL,
        filesize INTEGER NOT NULL,
        file_hash TEXT NOT NULL,
        duration_seconds REAL,
        num_tracks INTEGER,
        keywords TEXT,
        key_signature TEXT,
        tempo_bpm INTEGER,
        pitch_vector TEXT
    );
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_file_hash ON midi_files (file_hash);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_keywords ON midi_files (keywords);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_key_signature ON midi_files (key_signature);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_tempo_bpm ON midi_files (tempo_bpm);")
    conn.commit()
    return conn

def process_midi_file(conn, filepath):
    """Processes a single MIDI file and inserts its full data into the database."""
    cursor = conn.cursor()
    
    cursor.execute("SELECT id FROM midi_files WHERE filepath = ?", (filepath,))
    if cursor.fetchone():
        return False, None

    try:
        filesize = os.path.getsize(filepath)
        file_hash = get_file_hash(filepath)
        if not file_hash:
            return False, None

        duration = 0
        num_tracks = 0
        key_signature = None
        tempo_bpm = None
        pitch_vector = [0] * 12

        try:
            mid = mido.MidiFile(filepath)
            duration = mid.length
            num_tracks = len(mid.tracks)
            
            # Extract rich metadata
            for msg in mid:
                if msg.is_meta:
                    if msg.type == 'key_signature':
                        key_signature = msg.key
                    elif msg.type == 'set_tempo':
                        tempo_bpm = int(mido.tempo2bpm(msg.tempo))
                elif msg.type == 'note_on' and msg.velocity > 0:
                    pitch_class = msg.note % 12
                    pitch_vector[pitch_class] += 1

        except Exception as e:
            # Don't print during normal operation, but useful for debugging
            # print(f"Could not fully parse {filepath}: {e}")
            pass

        keywords = extract_keywords_from_path(filepath)
        filename = os.path.basename(filepath)
        pitch_vector_str = json.dumps(pitch_vector)

        cursor.execute("""
        INSERT INTO midi_files (filepath, filename, filesize, file_hash, duration_seconds, num_tracks, keywords, key_signature, tempo_bpm, pitch_vector)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (filepath, filename, filesize, file_hash, duration, num_tracks, keywords, key_signature, tempo_bpm, pitch_vector_str))
        
        # Return interesting data for live feedback
        feedback = {
            'key': key_signature,
            'tempo': tempo_bpm
        }
        return True, feedback
    except sqlite3.IntegrityError:
        return False, None
    except Exception:
        return False, None

def main():
    parser = argparse.ArgumentParser(description="Index a directory of MIDI files into a SQLite database with musical features.")
    parser.add_argument("midi_directory", type=str, help="The root directory of your MIDI files.")
    args = parser.parse_args()

    if not os.path.isdir(args.midi_directory):
        print(f"Error: Directory not found at '{args.midi_directory}'")
        return

    conn = setup_database()

    print(f"Scanning for MIDI files in '{args.midi_directory}'...")
    midi_files_to_process = []
    for root, _, files in os.walk(args.midi_directory):
        for file in files:
            if file.lower().endswith(('.mid', '.midi')):
                midi_files_to_process.append(os.path.join(root, file))
    
    print(f"Found {len(midi_files_to_process)} MIDI files. Indexing with musical analysis...")
    
    new_files_indexed = 0
    keys_found = set()
    with tqdm(total=len(midi_files_to_process), unit="file") as pbar:
        for filepath in midi_files_to_process:
            indexed, feedback = process_midi_file(conn, filepath)
            if indexed:
                new_files_indexed += 1
                if feedback and feedback.get('key') and feedback['key'] not in keys_found:
                    pbar.write(f"  -> Discovered new key: {feedback['key']}")
                    keys_found.add(feedback['key'])
            pbar.update(1)

    conn.commit()
    conn.close()

    print(f"\nIndexing complete. Added {new_files_indexed} new files to the database.")
    print(f"Database saved as '{DB_NAME}'")

if __name__ == "__main__":
    main()