import sys
import shutil
import os
from pathlib import Path
from datetime import datetime
from pypdf import PdfReader, PdfWriter  # Modern replacement for PyPDF2

from PyQt6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, 
                             QHBoxLayout, QTreeView, QPushButton, QLabel, 
                             QFileDialog, QMessageBox, QFrame, QSplitter, QCheckBox)
from PyQt6.QtCore import QDir, Qt
from PyQt6.QtGui import QFileSystemModel

# Import ROOT from your ingest script to ensure we look in the same place.
# If ingest.py is not importable (e.g. mongoengine missing), we default to the path defined below.
try:
    from ingest import ROOT as INGEST_ROOT
except ImportError:
    INGEST_ROOT = Path.home() / "organized_files"

class PDFStitcherApp(QMainWindow):
    def __init__(self):
        super().__init__()

        self.setWindowTitle("PDF Archive & Stitcher")
        self.resize(1000, 700)

        self.odd_file_path = None
        self.even_file_path = None

        # Main Layout
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)

        # Splitter to resize between browser and controls
        splitter = QSplitter(Qt.Orientation.Horizontal)
        main_layout.addWidget(splitter)

        # --- LEFT SIDE: File Browser ---
        self.model = QFileSystemModel()
        self.model.setRootPath(str(INGEST_ROOT))
        # Only show folders and files, hide hidden files
        self.model.setFilter(QDir.Filter.AllDirs | QDir.Filter.Files | QDir.Filter.NoDotAndDotDot)
        
        self.tree = QTreeView()
        self.tree.setModel(self.model)
        # Set the root index to INGEST_ROOT so the tree starts *inside* that folder
        self.tree.setRootIndex(self.model.index(str(INGEST_ROOT)))
        self.tree.setColumnWidth(0, 300)
        self.tree.setAnimated(True)
        self.tree.setIndentation(20)
        self.tree.setSortingEnabled(True)
        
        splitter.addWidget(self.tree)

        # --- RIGHT SIDE: Controls ---
        controls_panel = QFrame()
        controls_layout = QVBoxLayout(controls_panel)
        controls_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        splitter.addWidget(controls_panel)

        # Instruction
        title_label = QLabel("<h2>Stitch Controls</h2>")
        controls_layout.addWidget(title_label)
        controls_layout.addWidget(QLabel("Select a file in the browser, then click a button below."))

        controls_layout.addSpacing(20)

        # Odd File Selection
        self.lbl_odd = QLabel("<b>Odd Pages File:</b><br><i>None selected</i>")
        self.lbl_odd.setWordWrap(True)
        self.lbl_odd.setStyleSheet("border: 1px solid #ccc; padding: 5px; background: #f9f9f9;")
        controls_layout.addWidget(self.lbl_odd)

        btn_set_odd = QPushButton("Set as Odd File")
        btn_set_odd.clicked.connect(self.set_odd_file)
        controls_layout.addWidget(btn_set_odd)

        controls_layout.addSpacing(20)

        # Even File Selection
        self.lbl_even = QLabel("<b>Even Pages File:</b><br><i>None selected</i>")
        self.lbl_even.setWordWrap(True)
        self.lbl_even.setStyleSheet("border: 1px solid #ccc; padding: 5px; background: #f9f9f9;")
        controls_layout.addWidget(self.lbl_even)

        btn_set_even = QPushButton("Set as Even File")
        btn_set_even.clicked.connect(self.set_even_file)
        controls_layout.addWidget(btn_set_even)

        controls_layout.addSpacing(20)

        # Options
        self.chk_reverse_even = QCheckBox("Reverse Even Pages?")
        self.chk_reverse_even.setChecked(True)
        self.chk_reverse_even.setToolTip("Check this if your even pages were scanned last-to-first (standard ADF behavior).")
        controls_layout.addWidget(self.chk_reverse_even)

        controls_layout.addSpacing(20)

        # Action
        self.btn_stitch = QPushButton("Stitch Files Together")
        self.btn_stitch.setStyleSheet("background-color: #4CAF50; color: white; font-weight: bold; padding: 10px;")
        self.btn_stitch.clicked.connect(self.stitch_files)
        self.btn_stitch.setEnabled(False)
        controls_layout.addWidget(self.btn_stitch)

        # Add a stretch to push everything up
        controls_layout.addStretch()

        # Ensure directory exists
        if not INGEST_ROOT.exists():
            try:
                INGEST_ROOT.mkdir(parents=True, exist_ok=True)
            except Exception as e:
                QMessageBox.warning(self, "Path Error", f"Could not create root path: {e}")

    def get_selected_path(self):
        """Helper to get the full path of the file currently selected in the tree."""
        index = self.tree.currentIndex()
        if not index.isValid():
            return None
        return Path(self.model.filePath(index))

    def set_odd_file(self):
        path = self.get_selected_path()
        if path and path.is_file() and path.suffix.lower() == '.pdf':
            self.odd_file_path = path
            self.lbl_odd.setText(f"<b>Odd Pages File:</b><br>{path.name}")
            self.check_ready()
        else:
            QMessageBox.warning(self, "Invalid Selection", "Please select a valid PDF file in the list.")

    def set_even_file(self):
        path = self.get_selected_path()
        if path and path.is_file() and path.suffix.lower() == '.pdf':
            self.even_file_path = path
            self.lbl_even.setText(f"<b>Even Pages File:</b><br>{path.name}")
            self.check_ready()
        else:
            QMessageBox.warning(self, "Invalid Selection", "Please select a valid PDF file in the list.")

    def check_ready(self):
        """Enable the stitch button only if both files are selected."""
        self.btn_stitch.setEnabled(self.odd_file_path is not None and self.even_file_path is not None)

    def stitch_files(self):
        if not self.odd_file_path or not self.even_file_path:
            return

        # Generate a default filename based on timestamp
        default_name = f"stitched_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
        
        # Ask user where to save
        save_path, _ = QFileDialog.getSaveFileName(self, "Save Stitched PDF", 
                                                   str(INGEST_ROOT / default_name), 
                                                   "PDF Files (*.pdf)")
        
        if not save_path:
            return

        try:
            reader_odd = PdfReader(self.odd_file_path)
            reader_even = PdfReader(self.even_file_path)
            writer = PdfWriter()

            pages_odd = list(reader_odd.pages)
            pages_even = list(reader_even.pages)

            # Logic based on your stitchup.py requirement:
            # If the even pages are scanned in reverse order (common in duplex scanning), reverse them.
            if self.chk_reverse_even.isChecked():
                pages_even.reverse()

            # Interleave logic
            # Max pages is the length of the longer document
            max_pages = max(len(pages_odd), len(pages_even))

            for i in range(max_pages):
                # Add Odd page (Page 1, 3, 5...)
                if i < len(pages_odd):
                    writer.add_page(pages_odd[i])
                
                # Add Even page (Page 2, 4, 6...)
                if i < len(pages_even):
                    writer.add_page(pages_even[i])

            with open(save_path, "wb") as f_out:
                writer.write(f_out)

            QMessageBox.information(self, "Success", f"Stitched file saved to:\n{save_path}")
            
            # Refresh view just in case they saved it into the watched folder
            # Note: QFileSystemModel usually auto-refreshes, but this forces a check if needed.
            
        except Exception as e:
            QMessageBox.critical(self, "Error", f"An error occurred while stitching:\n{str(e)}")

def main():
    app = QApplication(sys.argv)
    window = PDFStitcherApp()
    window.show()
    sys.exit(app.exec())

if __name__ == "__main__":
    main()