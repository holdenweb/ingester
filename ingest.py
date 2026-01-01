#!/usr/bin/env python3
"""
File Organizer - Moves files into a date-based hierarchy with UUID naming and stores metadata in MongoDB.

Usage:
    python ingest.py <file1> [file2] [file3] ...

The script moves each file to: ROOT/YYYY/MM/DD/uuid-HH:MM:SS.ext
where uuid is a UUID4 string and the time reflects when the file was moved.

File metadata is stored in MongoDB database 'blogscraper', collection 'ingested'.
"""

import os
import sys
import shutil
import uuid
import hashlib
from datetime import datetime
from pathlib import Path
from typing import Optional

from mongoengine import (
    connect,
    Document,
    StringField,
    IntField,
    DateTimeField,
    DictField,
)

# Configure the root directory where files will be organized
ROOT = Path.home() / "organized_files"  # Change this to your desired root path

# MongoDB connection string (modify as needed)
MONGODB_URI = "mongodb://localhost:27017/blogscraper"


class IngestedFile(Document):
    """
    MongoDB document model for storing ingested file metadata.
    """

    # Original information
    original_path = StringField(required=True)
    original_filename = StringField(required=True)
    original_absolute_path = StringField()

    # Storage information
    stored_path = StringField(required=True)
    stored_filename = StringField(required=True)
    file_uuid = StringField(required=True, unique=True)

    # File characteristics
    file_size = IntField(required=True)  # Size in bytes
    file_extension = StringField()
    mime_type = StringField()

    # Checksums
    sha256_checksum = StringField(required=True)
    xxhash64_checksum = StringField()  # Optional, requires xxhash library

    # Timestamps
    ingestion_timestamp = DateTimeField(required=True)
    original_modified_time = DateTimeField()
    original_created_time = DateTimeField()

    # Additional metadata
    additional_metadata = DictField()
    description = StringField()

    meta = {
        "collection": "ingested",
        "indexes": [
            "original_path",
            "stored_path",
            "file_uuid",
            "sha256_checksum",
            "ingestion_timestamp",
        ],
    }

    def __str__(self):
        return f"IngestedFile({self.original_filename} -> {self.stored_filename})"


def calculate_sha256(file_path: Path) -> str:
    """
    Calculate SHA-256 checksum of a file.

    Args:
        file_path: Path to the file

    Returns:
        Hexadecimal SHA-256 checksum string
    """
    sha256_hash = hashlib.sha256()
    with open(file_path, "rb") as f:
        # Read file in chunks to handle large files efficiently
        for byte_block in iter(lambda: f.read(4096), b""):
            sha256_hash.update(byte_block)
    return sha256_hash.hexdigest()


def calculate_xxhash64(file_path: Path) -> Optional[str]:
    """
    Calculate xxHash64 checksum of a file (if xxhash library is available).

    Args:
        file_path: Path to the file

    Returns:
        Hexadecimal xxHash64 checksum string, or None if xxhash is not available
    """
    try:
        import xxhash

        xxh64 = xxhash.xxh64()
        with open(file_path, "rb") as f:
            for byte_block in iter(lambda: f.read(4096), b""):
                xxh64.update(byte_block)
        return xxh64.hexdigest()
    except ImportError:
        return None


def get_mime_type(file_path: Path) -> Optional[str]:
    """
    Attempt to determine the MIME type of a file.

    Args:
        file_path: Path to the file

    Returns:
        MIME type string or None
    """
    try:
        import magic

        mime = magic.Magic(mime=True)
        return mime.from_file(str(file_path))
    except (ImportError, Exception):
        # Fallback: use mimetypes module
        import mimetypes

        mime_type, _ = mimetypes.guess_type(str(file_path))
        return mime_type


def create_date_hierarchy(root: Path, timestamp: datetime) -> Path:
    """
    Create and return the directory path based on the current date.

    Args:
        root: The root directory for file organization
        timestamp: The datetime object to extract year/month/day from

    Returns:
        Path object representing the target directory
    """
    year = timestamp.strftime("%Y")
    month = timestamp.strftime("%m")
    day = timestamp.strftime("%d")

    target_dir = root / year / month / day
    target_dir.mkdir(parents=True, exist_ok=True)

    return target_dir


def generate_new_filename(timestamp: datetime, original_path: Path) -> tuple[str, str]:
    """
    Generate a new filename with UUID and timestamp.

    Args:
        timestamp: The datetime object for the filename
        original_path: Path object of the original file

    Returns:
        Tuple of (new_filename, file_uuid)
    """
    time_str = timestamp.strftime("%H:%M:%S")
    file_uuid = str(uuid.uuid4())

    # Preserve the original file extension
    extension = original_path.suffix

    new_filename = f"{file_uuid}@{time_str}{extension}"

    return new_filename, file_uuid


def move_file(file_path: str, root: Path) -> None:
    """
    Move a file to the organized hierarchy and store metadata in MongoDB.

    Args:
        file_path: String path to the file to move
        root: Root directory for the organized structure
    """
    source = Path(file_path)

    # Check if file exists
    if not source.exists():
        print(f"Error: File not found: {file_path}", file=sys.stderr)
        return

    # Check if it's actually a file
    if not source.is_file():
        print(f"Error: Not a file: {file_path}", file=sys.stderr)
        return

    # Get current timestamp
    timestamp = datetime.now()

    try:
        # Gather file information before moving
        file_size = source.stat().st_size
        original_modified_time = datetime.fromtimestamp(source.stat().st_mtime)

        # Try to get creation time (works on Windows, may be ctime on Unix)
        try:
            original_created_time = datetime.fromtimestamp(source.stat().st_birthtime)
        except AttributeError:
            # On Unix systems, st_birthtime may not exist, use st_ctime instead
            original_created_time = datetime.fromtimestamp(source.stat().st_ctime)

        # Calculate checksums before moving
        print(f"Calculating checksums for: {file_path}", file=sys.stderr)
        sha256_checksum = calculate_sha256(source)
        xxhash64_checksum = calculate_xxhash64(source)

        # Get MIME type
        mime_type = get_mime_type(source)

        # Create target directory
        target_dir = create_date_hierarchy(root, timestamp)

        # Generate new filename
        new_filename, file_uuid = generate_new_filename(timestamp, source)

        # Full target path
        target_path = target_dir / new_filename

        # Handle potential filename conflicts (though UUID collisions are extremely rare)
        if target_path.exists():
            print(
                f"Warning: Target file already exists (UUID collision): {target_path}",
                file=sys.stderr,
            )
            # Add a counter to make it unique
            counter = 1
            while target_path.exists():
                name_without_ext = target_path.stem
                new_filename = f"{name_without_ext}-{counter}{source.suffix}"
                target_path = target_dir / new_filename
                counter += 1

        # Move the file
        shutil.move(str(source), str(target_path))
        print(f"Moved: {file_path}", file=sys.stderr)
        print(f"    -> {target_path}", file=sys.stderr)

        # Store metadata in MongoDB
        ingested_file = IngestedFile(
            original_path=file_path,
            original_filename=source.name,
            original_absolute_path=str(source.resolve()),
            stored_path=str(target_path),
            stored_filename=new_filename,
            file_uuid=file_uuid,
            file_size=file_size,
            file_extension=source.suffix,
            mime_type=mime_type,
            sha256_checksum=sha256_checksum,
            xxhash64_checksum=xxhash64_checksum,
            ingestion_timestamp=timestamp,
            original_modified_time=original_modified_time,
            original_created_time=original_created_time,
            additional_metadata={
                "root_directory": str(root),
                "date_hierarchy": f"{timestamp.year}/{timestamp.month:02d}/{timestamp.day:02d}",
            },
        )

        ingested_file.save()
        print(f"Metadata saved to database (ID: {ingested_file.id})", file=sys.stderr)

    except Exception as e:
        print(f"Error processing {file_path}: {e}", file=sys.stderr)
        import traceback

        traceback.print_exc()


def connect_to_database(uri: str = MONGODB_URI) -> None:
    """
    Connect to MongoDB database.

    Args:
        uri: MongoDB connection URI
    """
    try:
        connect(host=uri)
        print(f"Connected to MongoDB: blogscraper database", file=sys.stderr)
    except Exception as e:
        print(f"Error connecting to MongoDB: {e}", file=sys.stderr)
        print("Please ensure MongoDB is running and accessible.", file=sys.stderr)
        sys.exit(1)


def main():
    """Main function to process command line arguments."""
    if len(sys.argv) < 2:
        print(
            "Usage: python ingest.py <file1> [file2] [file3] ...", file=sys.stderr
        )
        print(f"\nFiles will be organized under: {ROOT}", file=sys.stderr)
        print(f"Metadata will be stored in MongoDB: {MONGODB_URI}", file=sys.stderr)
        sys.exit(1)

    # Connect to MongoDB
    connect_to_database()

    # Get file paths from command line arguments
    file_paths = sys.argv[1:]

    # Ensure ROOT directory exists
    ROOT.mkdir(parents=True, exist_ok=True)
    print(f"Organizing files to: {ROOT}\n", file=sys.stderr)

    # Check for optional libraries
    try:
        import xxhash

        print("xxhash library available - will calculate xxHash64 checksums", file=sys.stderr)
    except ImportError:
        print("xxhash library not available - will skip xxHash64 checksums", file=sys.stderr)
        print("Install with: pip install xxhash", file=sys.stderr)

    print()

    # Process each file
    for file_path in file_paths:
        move_file(file_path, ROOT)
        print()

    print("Done!", file=sys.stderr)


if __name__ == "__main__":
    main()
