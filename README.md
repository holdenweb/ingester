# File Ingestion System with MongoDB Metadata Storage

This script moves files into a date-based hierarchy with UUID naming and stores comprehensive metadata in MongoDB.

## Features

- Organizes files into `ROOT/YYYY/MM/DD/` directory structure
- Renames files with UUID and timestamp: `uuid-HH:MM:SS.ext`
- Calculates SHA-256 and xxHash64 checksums
- Stores comprehensive metadata in MongoDB
- Tracks original and stored file paths
- Records file size, MIME type, and timestamps
- Creates database indexes for efficient querying

## Prerequisites

1. **MongoDB**: Must be running and accessible
   - Default connection: `mongodb://localhost:27017/blogscraper`
   - Database name: `blogscraper`
   - Collection name: `ingested`

2. **Python 3.8+**

## Installation

### 1. Install MongoDB (if not already installed)

**macOS:**
```bash
brew install mongodb-community
brew services start mongodb-community
```

**Ubuntu/Debian:**
```bash
sudo apt-get install mongodb
sudo systemctl start mongodb
```

**Windows:**
Download and install from https://www.mongodb.com/try/download/community

### 2. Install Python Dependencies

```bash
pip install -r requirements.txt
```

Or install individually:
```bash
pip install mongoengine xxhash python-magic
```

**Note on python-magic:**
- On Linux, you may need: `sudo apt-get install libmagic1`
- On macOS: `brew install libmagic`
- On Windows, python-magic may require additional setup

## Configuration

Edit the script to configure:

```python
# Root directory for organized files
ROOT = Path.home() / "organized_files"

# MongoDB connection string
MONGODB_URI = "mongodb://localhost:27017/blogscraper"
```

## Usage

```bash
python ingest.py <file1> [file2] [file3] ...
```

### Examples

**Ingest a single file:**
```bash
python ingest.py document.pdf
```

**Ingest multiple files:**
```bash
python ingest.py photo1.jpg photo2.jpg report.docx
```

**Ingest all files in current directory:**
```bash
python ingest.py *
```

## Stored Metadata

For each ingested file, the following metadata is stored in MongoDB:

### Original Information
- `original_path`: Path as provided in command line arguments
- `original_filename`: Original name of the file
- `original_absolute_path`: Absolute path resolved before moving

### Storage Information
- `stored_path`: Full path where file was moved to
- `stored_filename`: New UUID-based filename
- `file_uuid`: Unique UUID4 identifier

### File Characteristics
- `file_size`: Size in bytes
- `file_extension`: File extension (e.g., `.pdf`, `.jpg`)
- `mime_type`: MIME type (e.g., `application/pdf`)

### Checksums
- `sha256_checksum`: SHA-256 hash (always calculated)
- `xxhash64_checksum`: xxHash64 hash (if xxhash library available)

### Timestamps
- `ingestion_timestamp`: When the file was ingested
- `original_modified_time`: Original file modification time
- `original_created_time`: Original file creation/change time

### Additional Metadata
- `additional_metadata`: Dictionary containing:
  - `root_directory`: The ROOT path used
  - `date_hierarchy`: The date-based path structure

## Querying the Database

You can query the ingested files using MongoDB or mongoengine:

### Using MongoDB Shell

```bash
mongo blogscraper
```

```javascript
// Find all ingested files
db.ingested.find()

// Find files by extension
db.ingested.find({file_extension: ".pdf"})

// Find files by date
db.ingested.find({ingestion_timestamp: {$gte: ISODate("2024-01-01")}})

// Find file by checksum
db.ingested.find({sha256_checksum: "abc123..."})
```

### Using Python and mongoengine

```python
from mongoengine import connect
from ingest import IngestedFile

connect(host="mongodb://localhost:27017/blogscraper")

# Find all PDF files
pdf_files = IngestedFile.objects(file_extension=".pdf")

# Find files larger than 1MB
large_files = IngestedFile.objects(file_size__gte=1048576)

# Find files by original path
file = IngestedFile.objects(original_path="/path/to/file.txt").first()

# Find files by checksum
file = IngestedFile.objects(sha256_checksum="abc123...").first()
```

## Database Indexes

The following indexes are automatically created for efficient querying:
- `original_path`
- `stored_path`
- `file_uuid` (unique)
- `sha256_checksum`
- `ingestion_timestamp`

## Error Handling

The script handles various error conditions:
- Missing files
- Non-file paths (directories, symlinks)
- Permission errors
- Database connection failures
- Checksum calculation errors

All errors are reported to stderr while the script continues processing other files.

## Optional Dependencies

- **xxhash**: For faster checksumming (highly recommended for large files)
  - If not installed, SHA-256 will still be calculated
  - Install: `pip install xxhash`

- **python-magic**: For accurate MIME type detection
  - Falls back to mimetypes module if not available
  - Install: `pip install python-magic`

## Notes

- UUID collisions are extremely rare but handled by appending a counter
- Checksums are calculated before moving the file
- Original file timestamps are preserved in metadata
- Database connection is established once at startup
- All diagnostic output goes to stderr, leaving stdout clean

## Troubleshooting

**MongoDB connection error:**
- Ensure MongoDB is running: `sudo systemctl status mongodb`
- Check connection string in the script
- Verify MongoDB is listening on localhost:27017

**Import errors:**
- Install missing dependencies: `pip install -r requirements.txt`
- For python-magic, install system library: `brew install libmagic` or `apt-get install libmagic1`

**Permission errors:**
- Ensure you have read access to source files
- Ensure you have write access to ROOT directory
- Check MongoDB write permissions
