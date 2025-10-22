import sqlite3
import argparse
import os
import json
import math
import shutil
import mido
from collections import Counter

DB_NAME = 'midi_index.db'

# Priority list for categorization.
CATEGORY_PRIORITY_LIST = [
    'kick', 'snare', 'hat', 'clap', 'toms', 'drum', 'bass', 'guitar', 'lead', 'chords', 
    'keys', 'piano', 'synth', 'pad', 'arp', 'strings', 'flute', 'brass', 'organ', 
    'vox', 'pluck', 'bell', 'trumpet'
]

def _add_new_midi_to_db(conn, filepath):
    """Helper to fully process and add a newly created MIDI file to the database."""
    # This function re-uses the logic from the main indexer script
    # to process a file and add it to the database.
    try:
        # This is a simplified version of the indexer's process_midi_file
        filesize = os.path.getsize(filepath)
        hasher = hashlib.md5()
        with open(filepath, 'rb') as f:
            buf = f.read()
            hasher.update(buf)
        file_hash = hasher.hexdigest()

        mid = mido.MidiFile(filepath)
        duration = mid.length
        num_tracks = len(mid.tracks)
        key_signature = None
        tempo_bpm = None
        pitch_vector = [0] * 12

        for msg in mid:
            if msg.is_meta:
                if msg.type == 'key_signature': key_signature = msg.key
                elif msg.type == 'set_tempo': tempo_bpm = int(mido.tempo2bpm(msg.tempo))
            elif msg.type == 'note_on' and msg.velocity > 0:
                pitch_vector[msg.note % 12] += 1
        
        # Simplified keyword extraction for the new file
        keywords = ','.join(sorted(list(set(os.path.basename(filepath).lower().replace('_', ' ').split()))))
        pitch_vector_str = json.dumps(pitch_vector)

        cursor = conn.cursor()
        cursor.execute("""
        INSERT INTO midi_files (filepath, filename, filesize, file_hash, duration_seconds, num_tracks, keywords, key_signature, tempo_bpm, pitch_vector)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (filepath, os.path.basename(filepath), filesize, file_hash, duration, num_tracks, keywords, key_signature, tempo_bpm, pitch_vector_str))
        return True
    except Exception as e:
        print(f"  ERROR: Could not index new file {filepath}. Reason: {e}")
        return False

def extract_and_split_files(conn, args):
    """Reads multi-track MIDI files, splits them into single-track files, and saves them."""
    print(f"Starting MIDI track splitting process... Dry run: {not args.execute}")
    
    query, params = build_search_query(args, select_all=True)
    cursor = conn.cursor()
    cursor.execute(query, params)
    files_to_process = cursor.fetchall()

    if not files_to_process:
        print("No files matched your criteria.")
        return

    print(f"Found {len(files_to_process)} source files to process.")
    
    created_files_count = 0
    for row in files_to_process:
        original_data = {k[0]: row[i] for i, k in enumerate(cursor.description)}
        original_filepath = original_data['filepath']
        base_filename = os.path.splitext(original_data['filename'])[0]
        
        try:
            mid = mido.MidiFile(original_filepath)
        except Exception as e:
            print(f"- SKIPPING: Could not read '{original_filepath}'. Reason: {e}")
            continue

        print(f"- Processing '{original_filepath}' ({len(mid.tracks)} tracks)")
        track_keyword_counts = {}

        # The first track often contains global meta-messages (tempo, key) we want to preserve.
        meta_track = mido.MidiTrack()
        if mid.tracks:
            for msg in mid.tracks[0]:
                if msg.is_meta:
                    meta_track.append(msg)

        for track in mid.tracks:
            if not track.name:
                continue

            track_name_lower = track.name.lower()
            found_keyword = None
            for cat in CATEGORY_PRIORITY_LIST:
                if cat in track_name_lower:
                    found_keyword = cat
                    break
            
            if found_keyword:
                track_keyword_counts[found_keyword] = track_keyword_counts.get(found_keyword, 0) + 1
                idx = track_keyword_counts[found_keyword]

                tempo = original_data.get('tempo_bpm') or 120
                key = original_data.get('key_signature') or ''

                new_filename = f"{base_filename}_{tempo}_{key}_{found_keyword}_{idx}.mid".replace(' ', '_')
                dest_dir = os.path.join(os.getcwd(), found_keyword)
                dest_path = os.path.join(dest_dir, new_filename)

                print(f"  -> Found track '{track.name}'. Will create '{dest_path}'")

                if args.execute:
                    try:
                        new_mid = mido.MidiFile(type=1) # Type 1 for multi-track format
                        new_mid.tracks.append(meta_track)
                        new_mid.tracks.append(track)
                        
                        if not os.path.exists(dest_dir):
                            os.makedirs(dest_dir)
                        
                        new_mid.save(dest_path)
                        # We don't use the helper here as it's too slow to re-process
                        # A full re-index after is better.
                        created_files_count += 1

                    except Exception as e:
                        print(f"    ERROR: Could not create or save new MIDI file. Reason: {e}")

    if args.execute:
        conn.commit()
        print(f"\nSplitting complete. Created {created_files_count} new single-track MIDI files.")
        print("It is recommended to re-run the indexer to add them to the database.")
    else:
        print("\nThis was a dry run. No files were created. Use the --execute flag to perform the splitting.")

# ... (All other functions like find_duplicates, find_similar_files, search_files, show_stats, build_search_query remain the same) ...

def find_duplicates(conn):
    cursor = conn.cursor()
    cursor.execute("SELECT file_hash, GROUP_CONCAT(filepath, '\n') FROM midi_files GROUP BY file_hash HAVING COUNT(id) > 1 ORDER BY COUNT(id) DESC;")
    duplicates = cursor.fetchall()
    if not duplicates: print("No duplicate files found.")
    else:
        print(f"Found {len(duplicates)} sets of duplicate files.\n")
        for i, (file_hash, filepaths) in enumerate(duplicates):
            print(f"--- Set {i+1} (Hash: {file_hash[:10]}...) ---")
            print(filepaths)
            print()

def find_similar_files(conn, target_path, limit):
    cursor = conn.cursor()
    cursor.execute("SELECT pitch_vector FROM midi_files WHERE filepath = ?", (target_path,))
    result = cursor.fetchone()
    if not result or not result[0]:
        print(f"Could not find a pitch vector for '{target_path}'. Was it indexed correctly?")
        return
    target_vector = json.loads(result[0])
    cursor.execute("SELECT filepath, pitch_vector FROM midi_files WHERE pitch_vector IS NOT NULL")
    all_files = cursor.fetchall()
    distances = []
    for filepath, vector_str in all_files:
        if filepath == target_path: continue
        vector = json.loads(vector_str)
        target_norm = math.sqrt(sum(x*x for x in target_vector))
        vector_norm = math.sqrt(sum(x*x for x in vector))
        if target_norm == 0 or vector_norm == 0: continue
        norm_v1 = [x / target_norm for x in target_vector]
        norm_v2 = [x / vector_norm for x in vector]
        dist = euclidean_distance(norm_v1, norm_v2)
        distances.append((dist, filepath))
    distances.sort(key=lambda x: x[0])
    print(f"Found {len(distances)} potential matches. Top {limit} most similar files to '{target_path}':\n")
    for i in range(min(limit, len(distances))):
        dist, path = distances[i]
        print(f"{i+1}. {path} (Similarity Score: {1-dist:.3f})")

def build_search_query(args, select_all=False):
    if select_all:
        query = "SELECT * FROM midi_files WHERE 1=1"
    else:
        query = "SELECT filepath, duration_seconds, num_tracks, keywords, filesize, key_signature, tempo_bpm FROM midi_files WHERE 1=1"
    params = []
    if hasattr(args, 'keyword') and args.keyword: [ (query := query + " AND keywords LIKE ?", params.append(f"%{kw}%")) for kw in args.keyword ]
    if hasattr(args, 'filename') and args.filename: query += " AND filename LIKE ?"; params.append(f"%{args.filename}%")
    if hasattr(args, 'key') and args.key: query += " AND key_signature = ?"; params.append(args.key)
    if hasattr(args, 'min_bpm') and args.min_bpm: query += " AND tempo_bpm >= ?"; params.append(args.min_bpm)
    if hasattr(args, 'max_bpm') and args.max_bpm: query += " AND tempo_bpm <= ?"; params.append(args.max_bpm)
    return query, params

def search_files(conn, args):
    query, params = build_search_query(args)
    query += " ORDER BY tempo_bpm DESC, duration_seconds DESC LIMIT ?"; params.append(args.limit)
    cursor = conn.cursor(); cursor.execute(query, params); results = cursor.fetchall()
    if not results: print("No files matched your search criteria.")
    else:
        print(f"Found {len(results)} matching files (showing up to {args.limit}):\n")
        for path, dur, tracks, kw, size, key, bpm in results:
            print(f"Path: {path}")
            print(f"  - Key: {key}, BPM: {bpm}, Duration: {dur:.2f}s, Tracks: {tracks}")
            print(f"  - Keywords: {kw}")
            print()

def show_stats(conn):
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(id), SUM(filesize), COUNT(DISTINCT file_hash) FROM midi_files;")
    total_files, total_size_bytes, unique_files = cursor.fetchone()
    if not total_files: print("The database is empty. Run the indexer first."); return
    print("--- Global Stats ---")
    print(f"Total indexed files: {total_files}")
    print(f"Duplicate files:     {total_files - unique_files}")
    print(f"Total size:          {total_size_bytes / (1024*1024):.2f} MB")
    cursor.execute("SELECT key_signature, COUNT(id) FROM midi_files WHERE key_signature IS NOT NULL GROUP BY key_signature ORDER BY COUNT(id) DESC LIMIT 5;")
    top_keys = cursor.fetchall()
    if top_keys: print("\n--- Top 5 Keys ---"); [ print(f"- {key}: {count} files") for key, count in top_keys ]
    cursor.execute("SELECT AVG(tempo_bpm) FROM midi_files WHERE tempo_bpm IS NOT NULL;")
    avg_bpm = cursor.fetchone()[0]
    if avg_bpm: print("\n--- Tempo ---"); print(f"Average BPM: {avg_bpm:.2f}")

def main():
    parser = argparse.ArgumentParser(description="Search, analyze, and manage an indexed MIDI database.", formatter_class=argparse.RawTextHelpFormatter)
    subparsers = parser.add_subparsers(dest='command', required=True)

    subparsers.add_parser('duplicates', help='Find all duplicate files in the index.')
    subparsers.add_parser('stats', help='Show advanced statistics about the collection.')
    
    p_similar = subparsers.add_parser('similar', help='Find musically similar files to a given file.')
    p_similar.add_argument('filepath', type=str, help='Path to the MIDI file you want to find matches for.')
    p_similar.add_argument('--limit', type=int, default=10, help='Number of similar files to show.')

    search_parser = argparse.ArgumentParser(add_help=False)
    search_parser.add_argument('--keyword', type=str, action='append', help='Keyword to search for (e.g., bass, loop).')
    search_parser.add_argument('--filename', type=str, help='A string to match in the filename.')
    search_parser.add_argument('--key', type=str, help='Exact key signature to match (e.g., Am, C#maj).')
    search_parser.add_argument('--min-bpm', type=int, help='Minimum tempo in BPM.')
    search_parser.add_argument('--max-bpm', type=int, help='Maximum tempo in BPM.')

    p_search = subparsers.add_parser('search', help='Search for MIDI files with specific criteria.', parents=[search_parser])
    p_search.add_argument('--limit', type=int, default=20, help='Maximum number of results to return.')

    p_extract = subparsers.add_parser('extract', help='Splits multi-track MIDI files into single-track stems.', parents=[search_parser])
    p_extract.add_argument('--execute', action='store_true', help='Actually execute the splitting. If not set, runs in dry-run mode.')

    args = parser.parse_args()

    if not os.path.exists(DB_NAME):
        print(f"Error: Database '{DB_NAME}' not found. Please run the indexer script first.")
        return

    conn = sqlite3.connect(DB_NAME)

    if args.command == 'duplicates': find_duplicates(conn)
    elif args.command == 'stats': show_stats(conn)
    elif args.command == 'similar': find_similar_files(conn, args.filepath, args.limit)
    elif args.command == 'search': search_files(conn, args)
    elif args.command == 'extract': extract_and_split_files(conn, args)

    conn.close()

if __name__ == "__main__":
    main()