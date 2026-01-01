import sys
from pathlib import Path
from datetime import datetime
import fitz  # PyMuPDF
from pypdf import PdfReader, PdfWriter

from PyQt6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
                             QHBoxLayout, QTreeView, QPushButton, QLabel,
                             QFileDialog, QMessageBox, QFrame, QSplitter,
                             QCheckBox, QGroupBox, QRadioButton, QButtonGroup,
                             QScrollArea, QPlainTextEdit)
from PyQt6.QtCore import QDir, Qt, QIdentityProxyModel
from PyQt6.QtGui import QFileSystemModel, QPixmap, QImage

# --- Database Integration ---
from ingest import IngestedFile, connect_to_database, ROOT as INGEST_ROOT


# --- Helper Classes ---

class MongoDisplayProxyModel(QIdentityProxyModel):
    """Intercepts data to display 'Original Path' from DB instead of filename."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.path_cache = {}

    def data(self, index, role):
        if role == Qt.ItemDataRole.DisplayRole and index.column() == 0:
            source_index = self.mapToSource(index)
            file_path_on_disk = self.sourceModel().filePath(source_index)

            if file_path_on_disk in self.path_cache:
                return self.path_cache[file_path_on_disk]

            if Path(file_path_on_disk).is_file():
                try:
                    doc = IngestedFile.objects(stored_path=str(file_path_on_disk)).first()
                    if doc:
                        self.path_cache[file_path_on_disk] = doc.original_path
                        return doc.original_path
                except Exception:
                    pass

            original_name = super().data(index, role)
            self.path_cache[file_path_on_disk] = original_name
            return original_name

        return super().data(index, role)

class FileSelectionPanel(QGroupBox):
    """Reusable widget for selecting files and setting rotation."""
    def __init__(self, title, on_set_callback):
        super().__init__(title)
        self.file_path = None

        layout = QVBoxLayout()
        self.setLayout(layout)

        self.lbl_info = QLabel("<i>None selected</i>")
        self.lbl_info.setWordWrap(True)
        self.lbl_info.setStyleSheet("color: #555;")
        layout.addWidget(self.lbl_info)

        self.btn_set = QPushButton(f"Select {title}")
        self.btn_set.clicked.connect(on_set_callback)
        layout.addWidget(self.btn_set)

        # Rotation
        rot_layout = QHBoxLayout()
        rot_layout.addWidget(QLabel("Rotate:"))

        self.rot_group = QButtonGroup(self)
        self.rb_0 = QRadioButton("0°")
        self.rb_90 = QRadioButton("90°")
        self.rb_180 = QRadioButton("180°")
        self.rb_270 = QRadioButton("270°")
        self.rb_0.setChecked(True)

        for val, rb in zip([0, 90, 180, 270], [self.rb_0, self.rb_90, self.rb_180, self.rb_270]):
            self.rot_group.addButton(rb, val)
            rot_layout.addWidget(rb)

        rot_layout.addStretch()
        layout.addLayout(rot_layout)

    def set_file(self, path, display_name=None):
        self.file_path = path
        name_to_show = display_name if display_name else path.name
        self.lbl_info.setText(f"<b>{name_to_show}</b>")
        self.lbl_info.setStyleSheet("color: black; border: 1px solid #ccc; background: #e8f5e9; padding: 4px;")

    def get_rotation(self):
        return self.rot_group.checkedId()

class PDFStitcherApp(QMainWindow):
    def __init__(self):
        super().__init__()
        connect_to_database()

        self.setWindowTitle("PDF Archive & Stitcher")
        self.resize(1300, 850)

        # Main Layout
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QHBoxLayout(central)

        # === Splitter 1: Tree (Left) vs Everything Else (Right) ===
        main_splitter = QSplitter(Qt.Orientation.Horizontal)
        main_layout.addWidget(main_splitter)

        # 1. Left: File Tree
        self.fs_model = QFileSystemModel()
        self.fs_model.setRootPath(str(INGEST_ROOT))
        self.fs_model.setFilter(QDir.Filter.AllDirs | QDir.Filter.Files | QDir.Filter.NoDotAndDotDot)

        self.proxy_model = MongoDisplayProxyModel()
        self.proxy_model.setSourceModel(self.fs_model)

        self.tree = QTreeView()
        self.tree.setModel(self.proxy_model)
        root_idx = self.fs_model.index(str(INGEST_ROOT))
        self.tree.setRootIndex(self.proxy_model.mapFromSource(root_idx))
        self.tree.setColumnWidth(0, 350)
        self.tree.setAnimated(True)
        self.tree.setIndentation(15)
        self.tree.selectionModel().currentChanged.connect(self.on_selection_changed)

        main_splitter.addWidget(self.tree)

        # === Right Container (Vertical Split: Top Area / Bottom Controls) ===
        right_vertical_splitter = QSplitter(Qt.Orientation.Vertical)
        main_splitter.addWidget(right_vertical_splitter)

        # --- Top Area (Horizontal Split: Preview / Description) ---
        top_horizontal_splitter = QSplitter(Qt.Orientation.Horizontal)
        right_vertical_splitter.addWidget(top_horizontal_splitter)

        # 2a. Top Left: Preview Area
        preview_container = QFrame()
        preview_layout = QVBoxLayout(preview_container)
        preview_layout.setContentsMargins(0, 0, 0, 0)
        preview_layout.addWidget(QLabel("<b>Selection Preview (Page 1)</b>"))

        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.lbl_preview_image = QLabel("Select a file")
        self.lbl_preview_image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_preview_image.setStyleSheet("background-color: #ddd; color: #555;")
        self.scroll_area.setWidget(self.lbl_preview_image)

        preview_layout.addWidget(self.scroll_area)
        top_horizontal_splitter.addWidget(preview_container)

        # 2b. Top Right: Description Editor
        desc_container = QFrame()
        desc_layout = QVBoxLayout(desc_container)
        desc_layout.setContentsMargins(5, 0, 0, 0)

        desc_layout.addWidget(QLabel("<b>Description (Markdown)</b>"))

        self.txt_description = QPlainTextEdit()
        self.txt_description.setPlaceholderText("Enter file description here...")
        desc_layout.addWidget(self.txt_description)

        self.btn_save_desc = QPushButton("Save Description")
        self.btn_save_desc.clicked.connect(self.save_description)
        desc_layout.addWidget(self.btn_save_desc)

        top_horizontal_splitter.addWidget(desc_container)

        # 3. Bottom: Controls
        controls_panel = QFrame()
        controls_layout = QVBoxLayout(controls_panel)
        controls_layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        controls_layout.addWidget(QLabel("<h2>Stitch Controls</h2>"))

        self.panel_odd = FileSelectionPanel("Odd Pages File", self.set_odd_file)
        controls_layout.addWidget(self.panel_odd)

        controls_layout.addSpacing(5)

        self.panel_even = FileSelectionPanel("Even Pages File", self.set_even_file)
        controls_layout.addWidget(self.panel_even)

        controls_layout.addSpacing(10)

        self.chk_reverse_even = QCheckBox("Reverse Even Pages?")
        self.chk_reverse_even.setChecked(True)
        controls_layout.addWidget(self.chk_reverse_even)

        controls_layout.addSpacing(10)

        self.btn_stitch = QPushButton("Stitch Files Together")
        self.btn_stitch.setStyleSheet("background-color: #2196F3; color: white; font-weight: bold; padding: 12px;")
        self.btn_stitch.clicked.connect(self.stitch_files)
        self.btn_stitch.setEnabled(False)
        controls_layout.addWidget(self.btn_stitch)

        controls_layout.addStretch()
        right_vertical_splitter.addWidget(controls_panel)

        # Set Splitter Sizes
        main_splitter.setSizes([350, 950])
        # Give Preview and Description equal width
        top_horizontal_splitter.setSizes([450, 450])
        # Give Top area more height than controls
        right_vertical_splitter.setSizes([500, 300])

        if not INGEST_ROOT.exists():
            INGEST_ROOT.mkdir(parents=True, exist_ok=True)

    def get_selected_file_info(self):
        index = self.tree.currentIndex()
        if not index.isValid():
            return None, None
        display_name = index.data(Qt.ItemDataRole.DisplayRole)
        source_index = self.proxy_model.mapToSource(index)
        file_path = Path(self.fs_model.filePath(source_index))
        return file_path, display_name

    def on_selection_changed(self, current, previous):
        path, name = self.get_selected_file_info()

        # Clear previous state
        self.txt_description.clear()

        if path and path.is_file() and path.suffix.lower() == '.pdf':
            self.render_preview(path)
            self.load_description(path)
        else:
            self.lbl_preview_image.setText("No PDF selected")
            self.lbl_preview_image.setPixmap(QPixmap())

    def render_preview(self, path):
        try:
            doc = fitz.open(path)
            if doc.page_count < 1:
                self.lbl_preview_image.setText("Empty PDF")
                return
            page = doc.load_page(0)
            pix = page.get_pixmap(matrix=fitz.Matrix(1.5, 1.5))
            fmt = QImage.Format.Format_RGB888
            img = QImage(pix.samples, pix.width, pix.height, pix.stride, fmt)
            self.lbl_preview_image.setPixmap(QPixmap.fromImage(img))
            doc.close()
        except Exception as e:
            self.lbl_preview_image.setText(f"Preview Error:\n{str(e)}")

    def load_description(self, path):
        """Loads description from MongoDB if available."""
        try:
            doc = IngestedFile.objects(stored_path=str(path)).first()
            if doc and getattr(doc, 'description', None):
                self.txt_description.setPlainText(doc.description)
        except Exception as e:
            print(f"DB Load Error: {e}")

    def save_description(self):
        """Saves current text to MongoDB."""

        path, _ = self.get_selected_file_info()
        if not path or not path.is_file():
            QMessageBox.warning(self, "Error", "No file selected.")
            return

        text = self.txt_description.toPlainText()

        try:
            doc = IngestedFile.objects(stored_path=str(path)).first()
            if doc:
                doc.description = text
                doc.save()
                QMessageBox.information(self, "Saved", "Description updated successfully.")
            else:
                QMessageBox.warning(self, "Error", "File record not found in database.")
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Could not save description:\n{e}\n\nMake sure 'description' field exists in ingest.py")

    def set_odd_file(self):
        path, name = self.get_selected_file_info()
        if path and path.is_file() and path.suffix.lower() == '.pdf':
            self.panel_odd.set_file(path, name)
            self.check_ready()

    def set_even_file(self):
        path, name = self.get_selected_file_info()
        if path and path.is_file() and path.suffix.lower() == '.pdf':
            self.panel_even.set_file(path, name)
            self.check_ready()

    def check_ready(self):
        self.btn_stitch.setEnabled(self.panel_odd.file_path is not None and self.panel_even.file_path is not None)

    def stitch_files(self):
        if not self.panel_odd.file_path or not self.panel_even.file_path: return
        default_name = f"stitched_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
        save_path, _ = QFileDialog.getSaveFileName(self, "Save Stitched PDF", str(INGEST_ROOT / default_name), "PDF Files (*.pdf)")
        if not save_path: return

        try:
            reader_odd = PdfReader(self.panel_odd.file_path)
            reader_even = PdfReader(self.panel_even.file_path)
            writer = PdfWriter()

            pages_odd = list(reader_odd.pages)
            pages_even = list(reader_even.pages)

            if self.chk_reverse_even.isChecked(): pages_even.reverse()

            rot_odd = self.panel_odd.get_rotation()
            rot_even = self.panel_even.get_rotation()

            if rot_odd != 0:
                for p in pages_odd: p.rotate(rot_odd)
            if rot_even != 0:
                for p in pages_even: p.rotate(rot_even)

            max_pages = max(len(pages_odd), len(pages_even))
            for i in range(max_pages):
                if i < len(pages_odd): writer.add_page(pages_odd[i])
                if i < len(pages_even): writer.add_page(pages_even[i])

            with open(save_path, "wb") as f_out: writer.write(f_out)
            QMessageBox.information(self, "Success", f"Stitched file saved to:\n{save_path}")

        except Exception as e:
            QMessageBox.critical(self, "Error", f"An error occurred while stitching:\n{str(e)}")

def main():
    app = QApplication(sys.argv)
    window = PDFStitcherApp()
    window.show()
    sys.exit(app.exec())

if __name__ == "__main__":
    main()