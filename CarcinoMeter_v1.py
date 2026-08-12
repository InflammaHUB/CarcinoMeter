# =============================================================================
# INFLAMMAHUB: CarcinoMeter (v1.0)
# Author: Beatriz Carvalho <beacarvalho@biof.ufrj.br>
# Description: Advanced image analysis tool for organoids and spheroids quantification.
# =============================================================================

# =============================================================================
# 1. IMPORTS & DEPENDENCIES
# =============================================================================
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
from ttkthemes import ThemedTk 
from PIL import Image, ImageTk, PngImagePlugin  
import os
import sys
import cv2
import numpy as np
import pandas as pd 
import webbrowser
import pyperclip
from pathlib import Path
import threading
import queue
from concurrent.futures import ThreadPoolExecutor, as_completed
import logging
import hashlib
import getpass
from datetime import datetime

# =============================================================================
# 2. GLOBAL VARIABLES
# =============================================================================
version = '1.0.1 (Public Release)'

# =============================================================================
# 3. UTILITY FUNCTIONS
# Helper functions for file I/O and system paths
# =============================================================================
def generate_sha256_hash(data_string):
    """
    Generates a SHA-256 cryptographic hash from a given string payload.
    Args:
        data_string (str): The input string to be hashed.
    Returns:
        str: The hexadecimal representation of the computed hash.
    """
    return hashlib.sha256(data_string.encode('utf-8')).hexdigest()

def inject_png_metadata(file_path, comment_text):
    """
    Injects custom cryptographic validation seals and metadata into a generated image file without altering its visual pixel payload.
    Args:
        file_path (str/Path): Path to the target PNG image.
        comment_text (str): Custom description or metrics to embed inside the image metadata.
    """
    try:
        im = Image.open(file_path)
        pc_user = getpass.getuser()
        meta = PngImagePlugin.PngInfo()
        meta.add_text("Software", f"CarcinoMeter v{version}")
        meta.add_text("Source", "Laboratorio de Inflamacao UFRJ")
        meta.add_text("Description", comment_text)
        meta.add_text("Author", f"{pc_user} | Laboratorio de Inflamacao UFRJ")
        raw_pixels = im.tobytes()
        digital_seal = hashlib.sha256(raw_pixels).hexdigest()
        meta.add_text("DigitalSeal", digital_seal)
        im.save(file_path, "PNG", pnginfo=meta)
    except Exception as e:
        print(f"Metadata Injection Warning (PNG): {e}")

def cv2_imread_unicode(filename, flags=cv2.IMREAD_COLOR):
    """
    Reads an image from a file path that may contain non-ASCII/Unicode characters, preventing standard OpenCV crashing or loading failures.
    Args:
        filename (str/Path): Absolute or relative path to the image file.
        flags (int): OpenCV image reading flags (defaults to IMREAD_COLOR).
    Returns:
        numpy.ndarray: The decoded image, or None if reading fails.
    """
    try:
        n = np.fromfile(filename, dtype=np.uint8)
        return cv2.imdecode(n, flags)
    except Exception as e:
        print(f"Error reading image: {e}")
        return None

def cv2_imwrite_unicode(filename, img, params=None):
    """
    Writes an image matrix to a file path containing potential unicode characters, bypassing OpenCV limitations with non-ASCII file systems.
    Args:
        filename (str/Path): Target output file path.
        img (numpy.ndarray): The image matrix data to save.
        params (list, optional): OpenCV encoding parameters.
    Returns:
        bool: True if the file was written successfully, False otherwise.
    """
    try:
        ext = os.path.splitext(filename)[1]
        result, buf = cv2.imencode(ext, img, params)
        if result:
            with open(filename, 'wb') as f:
                f.write(buf)
            return True
        return False
    except Exception as e:
        print(f"Error writing image: {e}")
        return False

def get_resource_path(relative_path):
    """
    Resolves and returns the absolute path to an internal application resource, ensuring stability across native execution environments and compiled states.
    Args:
        relative_path (str): Relative path within the software directory.
    Returns:
        str: Absolute system path to the requested resource.
    """
    try:
        base_path = os.path.dirname(os.path.abspath(__file__))
    except NameError:
        base_path = os.path.abspath(".")
    return os.path.join(base_path, relative_path)

def open_help_file():
    """
    Locates and launches the HTML documentation file (CarcinoHelp.html) in the user's system default web browser.
    """
    try:
        internal_help_path = get_resource_path("CarcinoHelp.html")
        exe_dir = Path(sys.executable).parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent
        external_help_path = exe_dir / "CarcinoHelp.html"
        
        if external_help_path.exists():
            final_path = external_help_path
        elif os.path.exists(internal_help_path):
            final_path = Path(internal_help_path)
        else:
            messagebox.showerror("Error", "Help file (CarcinoHelp.html) was not found.")
            print("Help file not found.")
            return

        webbrowser.open(f'file://{str(final_path)}')
    except Exception as e:
        print(f"Error opening help: {e}")

def audit_secured_csv_file(csv_path):
    """
    Verifies the cryptographic integrity of an exported CarcinoMeter CSV file by recalculating its data payload hash and comparing it with the embedded DigitalSeal.
    Args:
        csv_path (str/Path): Path to the target report file.
    Returns:
        str: A report message confirming file authenticity or detailing a security violation.
    """
    try:
        with open(csv_path, "r", encoding="utf-8-sig", newline="") as f:
            lines = f.readlines()
        saved_signature = None
        data_lines = []
        
        for line in lines:
            if line.startswith("# DigitalSeal:"):
                saved_signature = line.replace("# DigitalSeal:", "").strip()
            elif line.startswith("#"):
                continue
            else:
                data_lines.append(line)
                
        if not saved_signature:
            return "VIOLATION DETECTED:\nMissing validation seal. This file is not authenticated."
            
        csv_content_payload = "".join(data_lines).strip()
        calculated_signature = hashlib.sha256(csv_content_payload.encode('utf-8')).hexdigest()
        
        if calculated_signature == saved_signature:
            return "SUCCESS: Spreadsheet results data is authentic. No violation detected."
        else:
            return "VIOLATION DETECTED:\nSpreadsheet content mismatch. Measurement values have been altered post-analysis."
            
    except Exception as e:
        return f"Audit Error: Could not read sheet structure. Details: {e}"
    
def audit_png_image_outputs(folder_path, parent_root=None):
    """
    Audits all PNG images inside a directory, validating their pixel data against the internal embedded metadata digital signature seal.
    Args:
        folder_path (str/Path): Path to the folder containing image outputs.
    Returns:
        str: A detailed tracking report log mapping the health status of each image.
    """    
    loading_win = None
    if parent_root:
        loading_win = tk.Toplevel(parent_root)
        loading_win.title("Audit in Progress")
        loading_win.geometry("450x100")
        loading_win.resizable(False, False)
        loading_win.transient(parent_root)
        loading_win.grab_set()
        loading_win.protocol("WM_DELETE_WINDOW", lambda: None)
        frame = ttk.Frame(loading_win, padding=15)
        frame.pack(fill=tk.BOTH, expand=True)

        ttk.Label(
            frame, 
            text="Auditing image metadata and pixel integrity...\nPlease wait. \nIt is normal if the window appears unresponsive for a moment.", 
            font=("Arial", 9), 
            justify=tk.CENTER
        ).pack(pady=(0, 10))
        parent_root.update()

    try:
        valid_exts = {".png"}
        files = [f for f in Path(folder_path).iterdir() if f.is_file() and f.suffix.lower() in valid_exts]
        
        if not files:
            return "No valid images found in the selected folder."
            
        report = []
        for file_path in files:
            try:
                im = Image.open(file_path)
                info = im.info
                
                if "DigitalSeal" not in info:
                    report.append(f"{file_path.name}: UNPROTECTED (Data integrity compromised)")
                    continue
                    
                saved_seal = info["DigitalSeal"]
                raw_pixels = im.tobytes()
                current_seal = hashlib.sha256(raw_pixels).hexdigest()
                
                if current_seal == saved_seal:
                    report.append(f"{file_path.name}: VALID (Authentic pixel data)")
                else:
                    report.append(f"{file_path.name}: VIOLATED (Data integrity compromised)")
            except Exception as e:
                report.append(f"{file_path.name}: ERROR (Could not read image metadata: {e})")

        return "\n".join(report)

    finally:
        if loading_win:
            loading_win.destroy()

def show_audit_results(parent_root, audit_text, title="Data Integrity Audit Report"):
    print(f"\n=== {title.upper()} ===")
    for line in audit_text.splitlines():
        print(line)
    print("-" * 40 + "\n")
    dialog = tk.Toplevel(parent_root)
    dialog.title(title)
    dialog.geometry("700x480")
    dialog.transient(parent_root)
    dialog.grab_set()

    frame = ttk.Frame(dialog, padding="10")
    frame.pack(fill=tk.BOTH, expand=True)
    lbl_title = ttk.Label(frame, text=title, font=("Helvetica", 11, "bold"))
    lbl_title.pack(anchor="w", pady=(0, 5))
    text_frame = ttk.Frame(frame)
    text_frame.pack(fill=tk.BOTH, expand=True)
    scrollbar = ttk.Scrollbar(text_frame)
    scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
    text_area = tk.Text(
        text_frame, 
        wrap=tk.NONE, 
        yscrollcommand=scrollbar.set, 
        font=("Consolas", 9)
    )
    text_area.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    scrollbar.config(command=text_area.yview)
    text_area.insert(tk.END, audit_text)
    text_area.config(state=tk.DISABLED)

    def save_report():
        timestamp = datetime.now().strftime('%Y-%m-%d_%H-%M-%S')
        default_filename = f"CarcinoMeter_Audit_{timestamp}.log"
        file_path = filedialog.asksaveasfilename(
            parent=dialog,
            title="Save Audit Report",
            initialfile=default_filename,
            defaultextension=".txt",
            filetypes=[("Text Files", "*.log"), ("All Files", "*.*")]
        )
        
        if file_path:
            try:
                header = (
                    "==================================================\n"
                    "        CARCINOMETER DATA INTEGRITY REPORT        \n"
                    f"Generated on: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
                    "==================================================\n\n"
                )
                with open(file_path, "w", encoding="utf-8") as f:
                    f.write(header + audit_text + "\n")
                messagebox.showinfo("Success", f"Audit report saved successfully:\n{file_path}", parent=dialog)
                print(f"Audit report saved to: {file_path}")
            except Exception as e:
                messagebox.showerror("Save Error", f"Could not save audit report:\n{e}", parent=dialog)

    btn_frame = ttk.Frame(frame)
    btn_frame.pack(fill=tk.X, pady=(10, 0))
    btn_save = ttk.Button(btn_frame, text="Save Audit Report", command=save_report, style="Accent.TButton")
    btn_save.pack(side=tk.LEFT, padx=5)
    btn_close = ttk.Button(btn_frame, text="Close", command=dialog.destroy)
    btn_close.pack(side=tk.RIGHT, padx=5)
    dialog.focus_set()

# =============================================================================
# 4. LOGGING SYSTEM
# Handles thread-safe logging
# =============================================================================
class QueueLogger(logging.Handler):
    def __init__(self, text_widget, file_handle):
        super().__init__()
        self.text_widget = text_widget
        self.file_handle = file_handle
        self.log_queue = queue.Queue()
        self.text_widget.after(100, self.process_queue)
        self.abort_requested = False
        self.is_running = False
        self.btn_start = None
        self.btn_back_auto = None

    def emit(self, record):
        log_entry = self.format(record).strip()
        self.log_queue.put(log_entry)
        if self.log_file_path and log_entry:
            timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]
            secured_log_line = f"[{timestamp}] {log_entry}\n"
            try:
                with open(self.log_file_path, "a", encoding="utf-8") as f:
                    f.write(secured_log_line)
            except Exception:
                pass

    def write(self, msg): 
        if msg.strip() or "_" in msg: 
            self.log_queue.put(msg.rstrip())
            self.write_to_file(msg.rstrip())
    
    def flush(self): 
        if self.file_handle:
            self.file_handle.flush()

    def write_to_file(self, msg):
        if self.file_handle:
            try:
                self.file_handle.write(f"{msg}\n")
                self.file_handle.flush()
            except Exception:
                pass

    def process_queue(self):
        try:
            while not self.log_queue.empty():
                msg = self.log_queue.get_nowait()
                self.text_widget.config(state=tk.NORMAL)
                self.text_widget.insert(tk.END, msg + "\n")
                self.text_widget.see(tk.END)
                self.text_widget.config(state=tk.DISABLED)
        except queue.Empty:
            pass
        finally:
            self.text_widget.after(100, self.process_queue)

# =============================================================================
# 5. CORE IMAGE PROCESSING LOGIC
# The main objective of the application: detects and measures spheroids
# =============================================================================
def process_spheroid_image(img_origin, file_origin, mm_per_pixel, output_base_dir, save_output=True, out_color="color", draw_scale_bar=True, scale_bar_mm=1.0, save_clean_image=True, processing_mode="Automatic", analysis_mode="brightfield", ui_mode="Isolated Spheroid (One per image)"):
    """
    Core computer algorithm. Applies custom bilateral filtering, dynamic Otsu thresholding, and morphological operations to segment and measure organoid/spheroid structures.
    Returns:
        tuple: A list of dicts containing all morphometric data rows and the annotated validation image.
    """
    log_buffer = []

    if save_output:
        log_buffer.append("_" * 44) 
        log_buffer.append(f"Processing: {file_origin}")

    gray_sphe = cv2.cvtColor(img_origin, cv2.COLOR_BGR2GRAY)
    h, w = gray_sphe.shape
    small_gray = cv2.resize(gray_sphe, (w // 10, h // 10), interpolation=cv2.INTER_LINEAR)
    small_bg = cv2.GaussianBlur(small_gray, (0, 0), sigmaX=15, sigmaY=15)
    background = cv2.resize(small_bg, (w, h), interpolation=cv2.INTER_LINEAR)
    flatfield = cv2.divide(gray_sphe, background, scale=255)
    blur_sphe = cv2.bilateralFilter(flatfield, 9, 75, 75)

    if analysis_mode == "fluorescence":
        _, thresh_sphe = cv2.threshold(blur_sphe, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    else:
        _, thresh_sphe = cv2.threshold(blur_sphe, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

    kernel_sphe = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
    opened_sphe = cv2.morphologyEx(thresh_sphe, cv2.MORPH_OPEN, kernel_sphe, iterations=1)
    closed_sphe = cv2.morphologyEx(opened_sphe, cv2.MORPH_CLOSE, kernel_sphe, iterations=3)
    contours_sphe, _ = cv2.findContours(closed_sphe, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(thresh_sphe, contours_sphe, -1, 255, -1)
    closed_sphe = thresh_sphe
    
    min_area = 2500
    h, w = gray_sphe.shape
    sphe_found = []

    if ui_mode == "Isolated Spheroid (One per image)":
        filtered_contours = [cnt for cnt in contours_sphe if cv2.contourArea(cnt) > min_area]
        if filtered_contours:
            center = np.array([w // 2, h // 2])
            filtered_contours.sort(key=lambda cnt: np.linalg.norm(np.mean(cnt, axis=0)[0] - center))
            sphe_found.append(filtered_contours[0]) 
    
    elif ui_mode == "Spheroid Scanning (Multiple per image)":
        for cnt in contours_sphe:
            if cv2.contourArea(cnt) > min_area:
                x_box, y_box, w_box, h_box = cv2.boundingRect(cnt)
                center_y = y_box + (h_box // 2)
                if center_y > (h * 0.90):
                    continue
                margin = 3
                if (x_box <= margin or 
                    y_box <= margin or 
                    (x_box + w_box) >= (w - margin) or 
                    (y_box + h_box) >= (h - margin)):
                    continue
                
                sphe_found.append(cnt)

    visual_img = img_origin.copy()
    contour_img = img_origin.copy()
    clean_img = img_origin.copy()
    spheroid_bbox = None
    scale_drawn = False
    rows_list = []

    if ui_mode == "Isolated Spheroid (One per image)":
        if sphe_found:
            single_sphe = sphe_found[0]
            
            area_px = cv2.contourArea(single_sphe)
            diam_px = 2 * np.sqrt(area_px / np.pi)
            perimeter_px = cv2.arcLength(single_sphe, True)
            
            rect = cv2.minAreaRect(single_sphe)
            box = cv2.boxPoints(rect)
            box = np.intp(box)
            spheroid_bbox = box
            
            (w_rect, h_rect) = rect[1]
            width_px = max(w_rect, h_rect)
            height_px = min(w_rect, h_rect)
            
            aspect_ratio = height_px / width_px if width_px > 0 else 0
            epsilon = 0.004 * perimeter_px
            smooth_contour = cv2.approxPolyDP(single_sphe, epsilon, True)
            smooth_perimeter_px = cv2.arcLength(smooth_contour, True)
            circularity = (4 * np.pi * area_px) / (smooth_perimeter_px ** 2) if smooth_perimeter_px > 0 else 0

            log_buffer.append("Organoid detected:")
            if mm_per_pixel > 0:
                log_buffer.append(f"   Area: {area_px * (mm_per_pixel**2):.2f} mm²")
                log_buffer.append(f"   Diameter: {diam_px * mm_per_pixel:.2f} mm")
                log_buffer.append(f"   Perimeter (Real | Smooth): {perimeter_px * mm_per_pixel:.2f} | {smooth_perimeter_px * mm_per_pixel:.2f} mm")
                log_buffer.append(f"   Height (min) | Width (max) : {height_px * mm_per_pixel:.2f} | {width_px * mm_per_pixel:.2f} mm")
            else:
                log_buffer.append(f"   Area: {area_px:.0f} px²")
                log_buffer.append(f"   Diameter: {diam_px:.2f} px")
                log_buffer.append(f"   Perimeter (Real | Smooth): {perimeter_px:.2f} | {smooth_perimeter_px:.2f} px")
                log_buffer.append(f"   Height (min) | Width (max) : {height_px:.2f} | {width_px:.2f} px")
                
            log_buffer.append(f"   Circularity (Smooth-based): {circularity:.2f}")
            log_buffer.append(f"   Aspect Ratio: {aspect_ratio:.2f}")

            for img in [visual_img, contour_img]:
                cv2.drawContours(img, [single_sphe], -1, (255, 255, 0), 2) 
                cv2.drawContours(img, [box], 0, (50, 0, 150), 2) 
                cv2.drawContours(img, [smooth_contour], -1, (128, 0, 128), 2) 

            font = cv2.FONT_HERSHEY_SIMPLEX
            if mm_per_pixel > 0:
                texts = [
                    f"Area: {area_px * (mm_per_pixel ** 2):.2f} mm2",
                    f"Diameter: {diam_px * mm_per_pixel:.2f} mm",
                    f"Perimeter: {perimeter_px * mm_per_pixel:.2f} mm",
                    f"Smooth Perimeter: {smooth_perimeter_px * mm_per_pixel:.2f} mm",
                    f"Height (min): {height_px * mm_per_pixel:.2f} mm",
                    f"Width (max): {width_px * mm_per_pixel:.2f} mm",
                    f"Circularity: {circularity:.2f}",
                    f"Aspect Ratio: {aspect_ratio:.2f}"
                ]
            else:
                texts = [
                    f"Area: {area_px:.0f} px2",
                    f"Diameter: {diam_px:.0f} px",
                    f"Perimeter: {perimeter_px:.0f} px",
                    f"Smooth Perimeter: {smooth_perimeter_px:.0f} px",
                    f"Height (min): {height_px:.0f} px",
                    f"Width (max): {width_px:.0f} px",
                    f"Circularity: {circularity:.2f}",
                    f"Aspect Ratio: {aspect_ratio:.2f}"
                ]
            
            tx = int(np.max(box[:, 0])) + 15
            ty = int(np.min(box[:, 1])) + 30
            if tx + 350 > w: tx = int(np.min(box[:, 0])) - 360
            tx = max(10, tx)
            ty = max(30, ty)
            for i, text in enumerate(texts):
                y_pos = ty + (i * 30)
                cv2.putText(visual_img, text, (tx, y_pos), font, 0.8, (169,169,169), 4) 
                cv2.putText(visual_img, text, (tx, y_pos), font, 0.8, (0,0,0), 3) 

            row_result = {"Image": file_origin, "Analysis_Mode": ui_mode, "Processing_Type": processing_mode, "Object_ID": "01", "Area_px": area_px}
            f = mm_per_pixel
            if f > 0: row_result["Area_mm2"] = area_px * (f**2)
            row_result["Diameter_px"] = diam_px
            if f > 0: row_result["Diameter_mm"] = diam_px * f
            row_result["Perimeter_px"] = perimeter_px
            if f > 0: row_result["Perimeter_mm"] = perimeter_px * f
            row_result["Sm_Perimeter_px"] = smooth_perimeter_px
            if f > 0: row_result["Sm_Perimeter_mm"] = smooth_perimeter_px * f
            row_result["Height_px"] = height_px
            if f > 0: row_result["Height_mm"] = height_px * f
            row_result["Width_px"] = width_px
            if f > 0: row_result["Width_mm"] = width_px * f
            row_result["Circularity"] = circularity
            row_result["Aspect_Ratio"] = aspect_ratio
            rows_list.append(row_result)

            if draw_scale_bar and mm_per_pixel > 0 and scale_bar_mm > 0:
                bar_px = int(scale_bar_mm / mm_per_pixel)
                text_bar = f"{scale_bar_mm} mm"
                (tw, th), _ = cv2.getTextSize(text_bar, font, 0.6, 2)
                pad = 50
                bx, by = int(np.max(spheroid_bbox[:, 0])), int(np.max(spheroid_bbox[:, 1]))
                x1 = max(pad, min(bx - bar_px - pad, w - pad - bar_px))
                y1 = max(pad, min(by + pad, h - pad - 10))
                x2 = x1 + bar_px
                cv2.line(visual_img, (x1, y1), (x2, y1), (169,169,169), 4)
                cv2.line(visual_img, (x1, y1), (x2, y1), (0,0,0), 3)
                cv2.putText(visual_img, text_bar, (x1 + (bar_px - tw) // 2, y1 + th + 5), font, 0.6, (169,169,169), 4)
                cv2.putText(visual_img, text_bar, (x1 + (bar_px - tw) // 2, y1 + th + 5), font, 0.6, (0,0,0), 3)
                scale_drawn = True

            if save_clean_image:
                x_b, y_b, w_b, h_b = cv2.boundingRect(single_sphe)
                margin = 60  
                cx1, cy1 = max(0, x_b - margin), max(0, y_b - margin)
                cx2, cy2 = min(w, x_b + w_b + margin), min(h, y_b + h_b + margin)
                clean_img = img_origin[cy1:cy2, cx1:cx2].copy()
                if scale_drawn:
                    ch_clean = clean_img.shape[:2][0]
                    cv2.line(clean_img, (30, ch_clean - 45), (30 + bar_px, ch_clean - 45), (169,169,169), 4)
                    cv2.line(clean_img, (30, ch_clean - 45), (30 + bar_px, ch_clean - 45), (0,0,0), 3)
                    cv2.putText(clean_img, text_bar, (30 + (bar_px - tw) // 2, ch_clean - 45 + th + 5), font, 0.6, (169,169,169), 4)
                    cv2.putText(clean_img, text_bar, (30 + (bar_px - tw) // 2, ch_clean - 45 + th + 5), font, 0.6, (0,0,0), 3)
        else:
            if save_output: log_buffer.append("No organoid detected.")
            rows_list.append({"Image": file_origin, "Analysis_Mode": ui_mode, "Object_ID": "None", "Processing_Mode": processing_mode, "Area_px": 0})

    elif ui_mode == "Spheroid Scanning (Multiple per image)":
        if sphe_found:
            if save_output: log_buffer.append(f"Scanning detected {len(sphe_found)} valid organoids:")
            font = cv2.FONT_HERSHEY_SIMPLEX
            
            for idx, cnt in enumerate(sphe_found):
                obj_id = f"{idx + 1:02d}"
                
                area_px = cv2.contourArea(cnt)
                diam_px = 2 * np.sqrt(area_px / np.pi)
                perimeter_px = cv2.arcLength(cnt, True)
                
                rect = cv2.minAreaRect(cnt)
                box = cv2.boxPoints(rect)
                box = np.intp(box)
                
                (w_rect, h_rect) = rect[1]
                width_px = max(w_rect, h_rect)
                height_px = min(w_rect, h_rect)
                
                aspect_ratio = height_px / width_px if width_px > 0 else 0
                epsilon = 0.003 * perimeter_px
                smooth_contour = cv2.approxPolyDP(cnt, epsilon, True)
                smooth_perimeter_px = cv2.arcLength(smooth_contour, True)
                circularity = (4 * np.pi * area_px) / (smooth_perimeter_px ** 2) if smooth_perimeter_px > 0 else 0

                for img in [visual_img, contour_img]:
                    cv2.drawContours(img, [cnt], -1, (255, 255, 0), 2) 
                    cv2.drawContours(img, [box], 0, (50, 0, 150), 2) 
                    cv2.drawContours(img, [smooth_contour], -1, (128, 0, 128), 2)

                tx = int(np.max(box[:, 0])) + 5
                ty = int(np.min(box[:, 1])) + 20
                if tx + 120 > w: tx = int(np.min(box[:, 0])) - 75
                tx = max(10, tx)
                ty = max(20, ty)

                area_txt = f"A: {area_px * (mm_per_pixel ** 2):.2f}mm2" if mm_per_pixel > 0 else f"A: {area_px:.0f}px"
                multi_texts = [f"ID: {obj_id}", area_txt, f"C: {circularity:.2f}"]
                
                for i, text in enumerate(multi_texts):
                    y_pos = ty + (i * 22)
                    cv2.putText(visual_img, text, (tx, y_pos), font, 0.55, (169,169,169), 3) 
                    cv2.putText(visual_img, text, (tx, y_pos), font, 0.55, (0,0,255), 2)

                row_result = {"Image": file_origin, "Analysis_Mode": ui_mode, "Processing_Type": processing_mode, "Object_ID": obj_id, "Area_px": area_px}
                f = mm_per_pixel
                if f > 0: row_result["Area_mm2"] = area_px * (f**2)
                row_result["Diameter_px"] = diam_px
                if f > 0: row_result["Diameter_mm"] = diam_px * f
                row_result["Perimeter_px"] = perimeter_px
                if f > 0: row_result["Perimeter_mm"] = perimeter_px * f
                row_result["Sm_Perimeter_px"] = smooth_perimeter_px
                if f > 0: row_result["Sm_Perimeter_mm"] = smooth_perimeter_px * f
                row_result["Height_px"] = height_px
                if f > 0: row_result["Height_mm"] = height_px * f
                row_result["Width_px"] = width_px
                if f > 0: row_result["Width_mm"] = width_px * f
                row_result["Circularity"] = circularity
                row_result["Aspect_Ratio"] = aspect_ratio
                rows_list.append(row_result)
        else:
            if save_output: log_buffer.append("No organoids detected in scanning.")
            rows_list.append({"Image": file_origin, "Analysis_Mode": ui_mode, "Object_ID": "None", "Processing_Mode": processing_mode, "Area_px": 0})

    if out_color.lower() in ["bw", "grayscale", "greyscale"]:
        visual_img = cv2.cvtColor(visual_img, cv2.COLOR_BGR2GRAY)
        contour_img = cv2.cvtColor(contour_img, cv2.COLOR_BGR2GRAY)
        clean_img = cv2.cvtColor(clean_img, cv2.COLOR_BGR2GRAY)

    if save_output and output_base_dir:
        name_base = os.path.splitext(file_origin)[0]
        img1 = img_origin.copy()
        img2 = cv2.cvtColor(thresh_sphe, cv2.COLOR_GRAY2BGR)
        if len(contour_img.shape) == 2:
            img3 = cv2.cvtColor(contour_img, cv2.COLOR_GRAY2BGR)
        else:
            img3 = contour_img.copy()

        def detail_font_style(img, title):
            h, w = img.shape[:2]
            font = cv2.FONT_HERSHEY_DUPLEX
            font_scale = max(0.8, w / 800.0)
            thickness = max(2, int(font_scale * 2.5))
            (tw, th), _ = cv2.getTextSize(title, font, font_scale, thickness)
            top_border = int(th * 3.5)
            margin = max(5, int(w * 0.015))
            bordered = cv2.copyMakeBorder(img, top_border, margin, margin, margin, cv2.BORDER_CONSTANT, value=(255, 255, 255))
            text_x = margin + (w - tw) // 2
            text_y = int((top_border + th) / 2)
            cv2.putText(bordered, title, (text_x, text_y), font, font_scale, (0, 0, 0), thickness, cv2.LINE_AA)
            
            return bordered

        img1_fmt = detail_font_style(img1, "Original")
        img2_fmt = detail_font_style(img2, "Threshold")
        img3_fmt = detail_font_style(img3, "Validation")

        detail_matrix = cv2.hconcat([img1_fmt, img2_fmt, img3_fmt])
        detail_full_path = os.path.join(output_base_dir, f"{name_base}_detail.png")
        cv2_imwrite_unicode(detail_full_path, detail_matrix)
        inject_png_metadata(detail_full_path, "Spheroid analysis summary report (Original, Threshold, and Validation).")

        quant_full_path = os.path.join(output_base_dir, f"{name_base}_quantified.png")
        cv2_imwrite_unicode(quant_full_path, visual_img)
        meta_area = rows_list[0]["Area_px"] if rows_list else 0
        meta_circ = rows_list[0]["Circularity"] if "Circularity" in rows_list[0] else 0
        inject_png_metadata(quant_full_path, f"Spheroid Metrics - Base Area: {meta_area}px, Circularity: {meta_circ:.4f}")

        if scale_drawn and save_clean_image and ui_mode == "Isolated Spheroid (One per image)": 
            clean_full_path = os.path.join(output_base_dir, f"{name_base}_clean.png")
            cv2_imwrite_unicode(clean_full_path, clean_img)
            inject_png_metadata(clean_full_path, "Clean isolated spheroid segment with anchored scale bar.")

    if save_output and log_buffer:
        print("\n".join(log_buffer))

    return rows_list, visual_img

# =============================================================================
# 6. CALIBRATION WINDOW
# =============================================================================
class CalibrationWindow(tk.Toplevel):
    """
    Graphical window used to compute the pixel-to-millimeter spatial conversion factor. 
    This class handles interactive image canvas operations (mouse drags, zooming, and panning), 
    manages manual line coordinates, and implements automated Hough Line Transform 
    algorithms to detect calibration scale bar elements dynamically.
    """
    def __init__(self, parent, app_instance):
        super().__init__(parent)
        self.title("Pixel Scale Calculator")
        self.geometry("900x700")
        self.app_instance = app_instance
        self.scale = 1.0
        self.transient(parent)
        self.grab_set()
        self.focus_force()
        self.canvas = tk.Canvas(self, bg="#333", cursor="cross")
        self.canvas.pack(fill=tk.BOTH, expand=True)
        
        btn_frame = ttk.Frame(self)
        btn_frame.pack(fill=tk.X, pady=10)
        ttk.Button(btn_frame, text="Load Scale Image", command=self.load_image).pack(side=tk.LEFT, padx=10)
        ttk.Button(btn_frame, text="Reset Line", command=self.reset).pack(side=tk.LEFT)
        ttk.Button(btn_frame, text="Confirm & Save", style="Accent.TButton", command=self.confirm).pack(side=tk.RIGHT, padx=10)
        self.lbl_info = ttk.Label(btn_frame, text="Click & Drag to draw a line over your ruler/bar.")
        self.lbl_info.pack(side=tk.LEFT, padx=20)
        self.canvas.bind("<Button-1>", self.on_down)
        self.canvas.bind("<B1-Motion>", self.on_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_up)
        self.canvas.bind("<MouseWheel>", self.on_zoom)
        self.canvas.bind("<Button-4>", self.on_zoom)
        self.canvas.bind("<Button-5>", self.on_zoom)
        
        self.img_data, self.img_path, self.tk_img = None, None, None
        self.factor, self.start, self.end, self.line = 0.0, None, None, None
        self.user_size_mm = 1.0
        self.zoom_level = 1.0
        self.pan_x = 0
        self.pan_y = 0

    def on_zoom(self, e):
        if self.img_data is None: return
        if e.delta > 0 or e.num == 4:
            fade = 1.2
        else:
            fade = 0.8
        
        new_zoom = max(1.0, min(10.0, self.zoom_level * fade))
        if new_zoom == self.zoom_level: return
        mx = self.canvas.canvasx(e.x)
        my = self.canvas.canvasy(e.y)
        img_x = (mx - self.pan_x) / self.scale
        img_y = (my - self.pan_y) / self.scale

        self.zoom_level = new_zoom
        
        h, w = self.img_data.shape[:2]
        cw, ch = 880, 600
        base_scale = min(cw/w, ch/h)
        self.scale = base_scale * self.zoom_level
        self.pan_x = mx - (img_x * self.scale)
        self.pan_y = my - (img_y * self.scale)
        
        self.display()

    def load_image(self):
        path = filedialog.askopenfilename(filetypes=[
            ("Images (*.png, *.jpg, *.jpeg, *.tif, *.tiff, *.bmp)", 
             (".png", ".PNG", ".jpg", ".JPG", ".jpeg", ".JPEG", ".tif", ".TIF", ".tiff", ".TIFF", ".bmp", ".BMP")),
            ("All Files", "*.*")
        ])
        if path:
            self.img_path = path
            self.img_data = cv2_imread_unicode(path)
            self.zoom_level = 1.0
            self.pan_x = 0
            self.pan_y = 0
            self.display()
            self.detect_scale_line()
    
    def display(self):
        if self.img_data is None: return
        self.canvas.delete("all")
        h, w = self.img_data.shape[:2]
        cw, ch = 880, 600
        
        if self.zoom_level == 1.0:
            base_scale = min(cw/w, ch/h)
            self.scale = base_scale * self.zoom_level
            self.pan_x = 0
            self.pan_y = 0
        
        nw, nh = int(w * self.scale), int(h * self.scale)
        img_r = cv2.resize(self.img_data, (nw, nh))
        self.tk_img = ImageTk.PhotoImage(Image.fromarray(cv2.cvtColor(img_r, cv2.COLOR_BGR2RGB)), master=self)
        self.canvas.config(width=min(nw, cw), height=min(nh, ch))
        self.canvas.create_image(self.pan_x, self.pan_y, anchor=tk.NW, image=self.tk_img)

        if self.start and self.end:
            s_x = int(self.start[0] * self.scale + self.pan_x)
            s_y = int(self.start[1] * self.scale + self.pan_y)
            e_x = int(self.end[0] * self.scale + self.pan_x)
            e_y = int(self.end[1] * self.scale + self.pan_y)
            self.line = self.canvas.create_line(s_x, s_y, e_x, e_y, fill="yellow", width=2)

    def on_down(self, e):
        if self.img_data is None: return
        img_x = (e.x - self.pan_x) / self.scale
        img_y = (e.y - self.pan_y) / self.scale
        self.start = (img_x, img_y)
        self.end = None
        if self.line: self.canvas.delete(self.line)

    def on_drag(self, e):
        if self.start:
            if self.line: self.canvas.delete(self.line)
            s_x = int(self.start[0] * self.scale + self.pan_x)
            s_y = int(self.start[1] * self.scale + self.pan_y)
            self.line = self.canvas.create_line(s_x, s_y, e.x, e.y, fill="yellow", width=2)

    def on_up(self, e):
        if self.start:
            img_x = (e.x - self.pan_x) / self.scale
            img_y = (e.y - self.pan_y) / self.scale
            h, w = self.img_data.shape[:2]
            img_x = max(0, min(int(img_x), w - 1))
            img_y = max(0, min(int(img_y), h - 1))
            self.end = (img_x, img_y)
            self.display()
            dist = np.sqrt((self.end[0] - self.start[0])**2 + (self.end[1] - self.start[1])**2)
            self.lbl_info.config(text=f"Line drawn successfully. ({dist:.1f} px)")

    def detect_scale_line(self):
        """
        Automatically detects a calibration scale bar candidate inside the loaded image.
        This method crops the four corners of the image into regions of interest (ROIs), 
        applies bilateral filtering, adaptive thresholding, and morphological operations, 
        and then utilizes the Probabilistic Hough Line Transform to scan for horizontal 
        line structures. If a candidate is found, it prompts the user for verification.
        """
        if self.img_data is None: return
        h, w = self.img_data.shape[:2]
        gray = cv2.cvtColor(self.img_data, cv2.COLOR_BGR2GRAY)
        box_w = int(w * 0.20)
        box_h = int(h * 0.20)
        
        corners = [
            {"name": "Bottom-Right", "x1": w - box_w, "y1": h - box_h, "x2": w, "y2": h},
            {"name": "Bottom-Left",  "x1": 0,         "y1": h - box_h, "x2": box_w, "y2": h},
            {"name": "Top-Right",    "x1": w - box_w, "y1": 0,         "x2": w, "y2": box_h},
            {"name": "Top-Left",     "x1": 0,         "y1": 0,         "x2": box_w, "y2": box_h}
        ]
        best_line = None
        max_len = 0
        offset_x, offset_y = 0, 0
        
        for corner in corners:
            roi = gray[corner["y1"]:corner["y2"], corner["x1"]:corner["x2"]]
            blur = cv2.bilateralFilter(roi, 5, 50, 50)
            thresh = cv2.adaptiveThreshold(blur, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, 
                                           cv2.THRESH_BINARY_INV, 15, 7)
            
            kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (15, 1))
            cleaned_roi = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, kernel)
            edges = cv2.Canny(cleaned_roi, 50, 150, apertureSize=3)
            lines = cv2.HoughLinesP(edges, rho=1, theta=np.pi/180, threshold=25, minLineLength=35, maxLineGap=15)
            
            if lines is not None:
                for line_vec in lines:
                    x1, y1, x2, y2 = line_vec.flatten()
                    if abs(y2 - y1) < abs(x2 - x1) * 0.15:
                        length = np.sqrt((x2 - x1)**2 + (y2 - y1)**2)
                        if length > max_len:
                            max_len = length
                            best_line = (x1, y1, x2, y2)
                            offset_x = corner["x1"]
                            offset_y = corner["y1"]
                            
        if best_line is not None:
            x1, y1, x2, y2 = best_line
            self.start = (float(x1 + offset_x), float(y1 + offset_y))
            self.end = (float(x2 + offset_x), float(y2 + offset_y))
            self.display()
            self.lbl_info.config(text="Line detected! Click 'Confirm' if correct, or drag to manual redraw.")
            answer = messagebox.askyesno("Scale Auto-Detection", "CarcinoMeter found a scale bar candidate. Is the drawn line correct?")
            if answer:
                self.confirm()
            else:
                self.reset()

    def reset(self):
        self.canvas.delete("all")
        self.factor = 0.0
        self.start = None
        self.end = None
        self.zoom_level = 1.0
        self.pan_x = 0
        self.pan_y = 0
        self.display()
        self.lbl_info.config(text="Click & Drag to draw a line over your ruler/bar.")

    def confirm(self):
        if self.start is not None and self.end is not None:
            user_input = simpledialog.askstring(
                "Scale Distance", 
                "Enter the real size of the drawn line in millimeters (mm):\n\n(e.g., 1.0 for 1mm, 0.2 for 200 micrometers)",
                parent=self
            )
            if user_input is None:
                return
                
            try:
                user_size = float(user_input.strip().replace(',', '.'))
                if user_size <= 0:
                    messagebox.showerror("Error", "The size must be greater than zero.")
                    return
            except ValueError:
                messagebox.showerror("Error", "Invalid input! Please enter a valid number.")
                return
                
            self.user_size_mm = user_size

            p1 = (int(self.start[0]), int(self.start[1]))
            p2 = (int(self.end[0]), int(self.end[1]))
            dist_real_px = np.sqrt((p2[0] - p1[0])**2 + (p2[1] - p1[1])**2)
            self.factor = self.user_size_mm / dist_real_px
            factor_str = f"{self.factor:.8f}"
            try:
                pyperclip.copy(factor_str)
                clipboard_success = True
            except Exception:
                clipboard_success = False
                print("Warning: Clipboard utility missing.\n")
            self.app_instance.set_factor(self.factor)
            print(f"\n--- NEW CALIBRATION CONVERSION ---")
            print(f"Line physical size entered: {self.user_size_mm} mm")
            print(f"Line pixel size calculated: {dist_real_px:.2f} px")
            print(f"Resulting factor: {factor_str} mm/px (Copied to clipboard)")
            self.save_calibration_image(factor_str, dist_real_px)
            if clipboard_success:
                messagebox.showinfo("Success", f"Factor: {factor_str} mm/px (Copied to clipboard)\nImage saved successfully.")
            else:
                messagebox.showinfo("Success", f"Factor: {factor_str} mm/px\n\nNote: Clipboard unavailable on this system.\nImage saved successfully.")
                
            self.destroy()
            self.destroy()
        else: messagebox.showerror("Error", "Draw line first.")

    def save_calibration_image(self, factor_str, line_px):
        """
        Generates and saves a visual calibration audit image with overlay texts and signatures.
        Args:
            factor_str (str): The calculated conversion factor formatted as a string (mm/px).
            line_px (float): The length of the user-drawn or detected calibration line in pixels.
        """
        if self.img_data is None or self.start is None or self.end is None: return
        p1 = (int(self.start[0]), int(self.start[1]))
        p2 = (int(self.end[0]), int(self.end[1]))
        cali_out = self.img_data.copy()
        cv2.line(cali_out, p1, p2, (0, 0, 255), 8)
        font = cv2.FONT_HERSHEY_SIMPLEX
        def draw_txt(img, txt, pos):
            cv2.putText(img, txt, pos, font, 1.5, (0, 0, 0), 6)
            cv2.putText(img, txt, pos, font, 1.5, (0, 0, 255), 3)
        draw_txt(cali_out, f"Scale Bar = {self.user_size_mm} mm ({line_px:.2f} px)", (20, 50))
        draw_txt(cali_out, f"Factor = {factor_str} mm/px", (20, 110))
        
        if self.img_path:
            path_obj = Path(self.img_path)
            safe_size_str = str(self.user_size_mm).replace('.', '_')
            cali_full_path = str(path_obj.parent / f"{path_obj.stem}_calibrated_{safe_size_str}mm.png")
            cv2_imwrite_unicode(cali_full_path, cali_out)
            inject_png_metadata(cali_full_path, f"Calibration Audit - Ruler size: {self.user_size_mm} mm, Calculated Factor: {factor_str} mm/px")

# =============================================================================
# 7. MAIN APPLICATION CLASS
# =============================================================================
class CarcinoMeterApp:
    """
    The main orchestrator class for the CarcinoMeter application.
    This class constructs the primary graphical user interface (GUI) using Tkinter, 
    manages user configuration states (processing modes, scale lengths, file formats), 
    coordinates thread-isolated automated batch operations, and interfaces directly 
    with the core computer vision algorithms and cryptographic integrity modules.
    """
    def __init__(self, root):
        self.root = root
        self.root.title(f"InflammaHUB: CarcinoMeter v{version}")
        self.root.geometry("1280x750")

        try:
            icon_path = get_resource_path("icon.ico")
            if os.path.exists(icon_path):
                self.root.iconbitmap(icon_path)
        except Exception as e:
            print(f"Note: Could not load application window icon: {e}")
        
        self.var_factor = tk.StringVar(master=self.root, value="0.0")
        self.var_folder = tk.StringVar(master=self.root)
        self.var_ext = tk.StringVar(master=self.root)
        self.var_csv = tk.StringVar(master=self.root, value="USA")
        self.var_mode = tk.StringVar(master=self.root, value="Brightfield")
        self.var_color = tk.StringVar(master=self.root, value="Color")
        self.analysis_mode = tk.StringVar(master=self.root, value="Isolated Spheroid (One per image)")

        self.var_scale_active = tk.BooleanVar(master=self.root, value=True)
        self.var_scale_len = tk.StringVar(master=self.root, value="1.0")
        self.var_clean_img = tk.BooleanVar(master=self.root, value=True)

        self.img_list = []
        self.filtered_img_list = []
        self.current_manual_path = None
        self.current_manual_data = None
        self.processed_img_display = None
        self.log_handle = None
        
        self.setup_file_logging()
        self.setup_ui()
        self.redirect_logging()
        print(f"Welcome to CarcinoMeter v{version}")
        print(f"Logs will be saved to: {self.log_file}")
        print("Setup settings to begin.")

    def get_safe_float(self, tk_var):
        try: return float(tk_var.get().replace(',', '.'))
        except ValueError: return 0.0

    def setup_file_logging(self):
        try:
            log_dir = Path.home() / "Documents" / "Carcinologs"
            os.makedirs(log_dir, exist_ok=True)
            now = datetime.now()
            self.log_file = log_dir / f"log_{now.strftime('%Y-%m-%d_%H-%M-%S')}.log"
            self.log_handle = open(self.log_file, "w", encoding="utf-8")
            
            header = (
                "=============================================================================================\n"
                "|                                                                                           |\n"
                "|                                  I N F L A M M A H U B                                    |\n"
                f"|                                    CarcinoMeter v{version}                                    |\n"
                "|                                                                                           |\n"
                "|                                                                                           |\n"
                "|   A Python program from Laboratório de Inflamação (IBCCF/UFRJ), dedicated                 |\n"
                "|   to advanced image analysis of organoids and spheroids.                                  |\n"
                "|                                                                                           |\n"
                "=============================================================================================\n"
                "\nAuthor: Beatriz Carvalho <beacarvalho@biof.ufrj.br>\n"
                f"Started at: {now.strftime('%Y-%m-%d %H:%M:%S')}\n"
                "\n"
            )
            self.log_handle.write(header)
            self.log_handle.flush()
        except Exception as e:
            print(f"Error creating log: {e}"); self.log_handle = None

    def setup_ui(self):
        left = ttk.Frame(self.root, width=360, padding=10)
        left.pack(side=tk.LEFT, fill=tk.Y)
        left.pack_propagate(False) 

        h_frame = ttk.Frame(left); h_frame.pack(fill=tk.X, pady=(0, 10))
        ttk.Label(h_frame, text="I N F L A M M A H U B", font=("Arial", 16, "bold"), foreground="#CC0000").pack(anchor=tk.CENTER)
        ttk.Label(h_frame, text="CarcinoMeter", font=("Arial", 24, "bold"), foreground="#333").pack(anchor=tk.CENTER, pady=5)
        lbl_version = ttk.Label(h_frame, text=f"Version {version}", font=("Arial", 10), foreground="gray", cursor="hand2")
        lbl_version.pack(anchor=tk.CENTER)
        lbl_version.bind("<Button-1>", self.check_latest_version)
        ttk.Separator(left).pack(fill=tk.X, pady=5)
        
        t_frame = ttk.Frame(left); t_frame.pack(fill=tk.X, pady=5)
        btn_container = ttk.Frame(t_frame)
        btn_container.pack(anchor=tk.CENTER)
        ttk.Button(btn_container, text="Reset", command=self.reset_app, width=9).pack(side=tk.LEFT, padx=3)
        ttk.Button(btn_container, text="Help", command=open_help_file, width=9).pack(side=tk.LEFT, padx=3)
        ttk.Button(btn_container, text="Audit", command=self.run_security_audit, width=9).pack(side=tk.LEFT, padx=3)
        ttk.Button(btn_container, text="Contact", command=self.contact_author, width=9).pack(side=tk.LEFT, padx=3)

        fr_mode = ttk.Frame(left); fr_mode.pack(fill=tk.X, pady=5)
        ttk.Label(fr_mode, text="Mode:", font=("Arial", 10, "bold")).pack(side=tk.LEFT, padx=2)
        self.mode_combo = ttk.Combobox(
            fr_mode, 
            textvariable=self.analysis_mode, 
            values=["Isolated Spheroid (One per image)", "Spheroid Scanning (Multiple per image)"],
            state="readonly",
            width=22
        )
        self.mode_combo.pack(side=tk.RIGHT, fill=tk.X, expand=True)
        self.mode_combo.bind("<<ComboboxSelected>>", self.update_ui_for_mode)

        self.set_frame = ttk.LabelFrame(left, text="Settings", padding=10)
        self.set_frame.pack(fill=tk.X, pady=10)

        fr = ttk.Frame(self.set_frame); fr.pack(fill=tk.X, pady=2)
        ttk.Label(fr, text="Conversion Factor:").pack(side=tk.LEFT)
        self.entry_factor = ttk.Entry(fr, textvariable=self.var_factor, width=15)
        self.entry_factor.pack(side=tk.RIGHT)
        ttk.Button(self.set_frame, text="Generate Factor...", command=self.open_calibrator).pack(fill=tk.X, pady=2)

        g_frame = ttk.Frame(self.set_frame); g_frame.pack(fill=tk.X, pady=5)
        g_frame.columnconfigure(1, weight=1)
        ttk.Label(g_frame, text="CSV Format:").grid(row=0, column=0, sticky="w", pady=2)
        ttk.Combobox(g_frame, textvariable=self.var_csv, values=["USA", "BRA"], width=8, state="readonly").grid(row=0, column=1, sticky="e")
        ttk.Label(g_frame, text="File Extension:").grid(row=1, column=0, sticky="w", pady=2)
        self.entry_ext = ttk.Entry(g_frame, textvariable=self.var_ext, width=10, state="readonly")
        self.entry_ext.grid(row=1, column=1, sticky="e")
        self.entry_ext.bind("<Button-1>", self.on_extension_click)
        ttk.Label(g_frame, text="Analysis Mode:").grid(row=2, column=0, sticky="w", pady=2)
        ttk.Combobox(g_frame, textvariable=self.var_mode, values=["Brightfield", "Fluorescence"], width=12, state="readonly").grid(row=2, column=1, sticky="e")
        ttk.Label(g_frame, text="Output Color:").grid(row=3, column=0, sticky="w", pady=2)
        ttk.Combobox(g_frame, textvariable=self.var_color, values=["Color", "Grayscale"], width=12, state="readonly").grid(row=3, column=1, sticky="e")

        self.sb_frame = ttk.Frame(self.set_frame); self.sb_frame.pack(fill=tk.X, pady=5)
        self.chk_scale = ttk.Checkbutton(self.sb_frame, text="Scale Bar", variable=self.var_scale_active, command=self.toggle_scale_entry)
        self.chk_scale.pack(side=tk.LEFT)
        
        self.entry_scale = ttk.Entry(self.sb_frame, textvariable=self.var_scale_len, width=5)
        self.entry_scale.pack(side=tk.RIGHT)
        
        self.lbl_size_mm = ttk.Label(self.sb_frame, text="Size(mm):")
        self.lbl_size_mm.pack(side=tk.RIGHT)

        self.clean_frame = ttk.Frame(self.set_frame); self.clean_frame.pack(fill=tk.X, pady=(0, 5))
        self.chk_clean = ttk.Checkbutton(self.clean_frame, text="Generate Clean Images", variable=self.var_clean_img)
        self.chk_clean.pack(side=tk.LEFT)

        ttk.Button(left, text="Load Folder...", command=self.load_folder, style="Accent.TButton").pack(fill=tk.X, pady=5)

        log_frame = ttk.LabelFrame(left, text="Event Log", padding=5)
        log_frame.pack(side=tk.BOTTOM, fill=tk.BOTH, expand=True, pady=5)
        self.txt_log = tk.Text(log_frame, height=10, width=30, state=tk.DISABLED, font=("Courier New", 8))
        scr = ttk.Scrollbar(log_frame, command=self.txt_log.yview)
        self.txt_log.config(yscrollcommand=scr.set); self.txt_log.pack(side=tk.LEFT, fill=tk.BOTH, expand=True); scr.pack(side=tk.RIGHT, fill=tk.Y)

        self.right_panel = ttk.Frame(self.root, padding=20); self.right_panel.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)
        
        self.f_menu = ttk.Frame(self.right_panel)
        self.f_auto = ttk.Frame(self.right_panel)
        self.f_manual = ttk.Frame(self.right_panel)
        
        self.f_menu.place(relx=0.5, rely=0.5, anchor=tk.CENTER) 
        ttk.Label(self.f_menu, text="Processing Menu", font=("Arial", 18)).pack(pady=20)
        ttk.Button(self.f_menu, text="Automatic Batch Analysis", command=self.show_auto, width=30).pack(pady=10)
        ttk.Button(self.f_menu, text="Manual Processing", command=self.show_manual, width=30).pack(pady=10)
        self.lbl_status = ttk.Label(self.f_menu, text="Please load a folder first.", font=("Arial", 10, "italic")); self.lbl_status.pack(pady=20)

        self.f_auto_center = ttk.Frame(self.f_auto); self.f_auto_center.place(relx=0.5, rely=0.5, anchor=tk.CENTER)
        ttk.Label(self.f_auto_center, text="Automatic Batch", font=("Arial", 14)).pack(pady=20)
        self.prog = ttk.Progressbar(self.f_auto_center, length=400, mode='determinate'); self.prog.pack(pady=20)
        self.lbl_prog = ttk.Label(self.f_auto_center, text="Ready"); self.lbl_prog.pack()
        self.btn_start = ttk.Button(self.f_auto_center, text="Start", command=self.run_auto, style="Accent.TButton")
        self.btn_start.pack(pady=20)
        self.btn_back_auto = ttk.Button(self.f_auto_center, text="Back", command=self.handle_auto_back)
        self.btn_back_auto.pack()

        m_top = ttk.Frame(self.f_manual); m_top.pack(fill=tk.X)
        ttk.Label(m_top, text="Search Image:").pack(side=tk.LEFT)
        self.combo_img = ttk.Combobox(m_top, width=40)
        self.combo_img.pack(side=tk.LEFT, padx=10)
        self.combo_img.bind('<KeyRelease>', self.on_combo_key); self.combo_img.bind('<<ComboboxSelected>>', self.on_manual_sel)
        ttk.Button(m_top, text="Back", command=self.show_menu).pack(side=tk.RIGHT)

        self.f_img_box = ttk.Frame(self.f_manual, style="White.TFrame"); self.f_img_box.pack(fill=tk.BOTH, expand=True, pady=10); self.f_img_box.pack_propagate(False)
        self.lbl_img = ttk.Label(self.f_img_box, text="No image", anchor=tk.CENTER); self.lbl_img.pack(fill=tk.BOTH, expand=True); self.lbl_img.bind("<Configure>", self.resize_manual)

        m_bot = ttk.Frame(self.f_manual); m_bot.pack(fill=tk.X)
        sl_fr = ttk.Frame(m_bot); sl_fr.pack(side=tk.LEFT, fill=tk.X, expand=True)
        ttk.Label(sl_fr, text="Brightness").grid(row=0, column=0)
        self.sl_bri = ttk.Scale(sl_fr, from_=-100, to=100, command=self.update_manual); self.sl_bri.set(0); self.sl_bri.grid(row=0, column=1, sticky="ew", padx=5)
        ttk.Label(sl_fr, text="Contrast").grid(row=1, column=0)
        self.sl_con = ttk.Scale(sl_fr, from_=0.1, to=3.0, command=self.update_manual); self.sl_con.set(1.0); self.sl_con.grid(row=1, column=1, sticky="ew", padx=5)
        sl_fr.columnconfigure(1, weight=1)
        ttk.Button(m_bot, text="Measure", command=self.measure_manual, style="Accent.TButton").pack(side=tk.RIGHT, padx=10)
        self.var_factor.trace_add("write", self._check_factor_state)
        self._check_factor_state()

        self.show_menu()

    def on_extension_click(self, event=None):
        if not self.var_folder.get():
            initial_ext = simpledialog.askstring(
                "Set Extension", 
                "Enter the target file extension (e.g., jpg, png, tif):",
                initialvalue=self.var_ext.get()
            )
            if initial_ext:
                clean_ext = initial_ext.replace(".", "").strip()
                self.entry_ext.config(state="normal")
                self.var_ext.set(clean_ext)
                self.entry_ext.config(state="readonly")
                print(f"Initial extension set to: {clean_ext}")
            return

        confirm = messagebox.askyesno(
            "Change Extension", 
            "Do you want to reload the current folder with a different file extension?"
        )
        
        if confirm:
            new_ext = simpledialog.askstring(
                "New Extension", 
                "Enter the new file extension (e.g., jpg, png, tif):",
                initialvalue=self.var_ext.get()
            )
            
            if new_ext:
                clean_ext = new_ext.replace(".", "").strip()
                self.entry_ext.config(state="normal")
                self.var_ext.set(clean_ext)
                self.entry_ext.config(state="readonly")
                d = self.var_folder.get()
                print(f"Reloading folder: {d} with new extension: {clean_ext}")
                self.img_list = sorted(list(Path(d).glob(f"*.{clean_ext.lower()}")) + list(Path(d).glob(f"*.{clean_ext.upper()}")))
                self.img_list = list(dict.fromkeys(self.img_list))
                
                if not self.img_list: 
                    messagebox.showwarning("Warning", f"No images found matching *.{clean_ext} in this folder.")
                    self.lbl_status.config(text="No images loaded.")
                else:
                    print(f"Successfully reloaded {len(self.img_list)} images.")
                    self.lbl_status.config(text=f"Loaded {len(self.img_list)} images ({clean_ext}).")
                    
                if hasattr(self, 'combo_img'):
                    all_names = [p.name for p in self.img_list]
                    self.combo_img['values'] = all_names
                    self.filtered_img_list = all_names
                    if self.img_list:
                        self.combo_img.current(0)
                        self.on_manual_sel()

    def toggle_scale_entry(self):
        if self.var_scale_active.get():
            self.entry_scale.config(state='normal')
            self.chk_clean.config(state='normal')
        else:
            self.entry_scale.config(state='disabled')
            self.chk_clean.config(state='disabled')
    
    def _check_factor_state(self, *args):
        factor = self.get_safe_float(self.var_factor)
        if factor <= 0.0:
            self.chk_scale.config(state=tk.DISABLED)
            self.var_scale_active.set(False)
            self.toggle_scale_entry()
        else:
            self.chk_scale.config(state=tk.NORMAL)

    def update_ui_for_mode(self, event=None):
        selected_mode = self.analysis_mode.get()
        """
        Dynamically alters the sidebar options panel interface layout depending on whether mode the user is running.
        """
        try:
            self.show_menu()
        except Exception as e:
            print(f"Note: Could not return to menu: {e}")
        
        if selected_mode == "Isolated Spheroid (One per image)":
            self.sb_frame.pack(fill=tk.X, pady=5)
            self.clean_frame.pack(fill=tk.X, pady=(0, 5))
            
        elif selected_mode == "Spheroid Scanning (Multiple per image)":
            self.sb_frame.pack_forget()
            self.clean_frame.pack_forget()

    def redirect_logging(self):
        h = QueueLogger(self.txt_log, self.log_handle)
        sys.stdout = h; sys.stderr = h

    def show_menu(self): 
        self.f_auto.pack_forget()
        self.f_manual.pack_forget()
        self.f_menu.place(relx=0.5, rely=0.5, anchor=tk.CENTER)
        
    def show_auto(self):
        if not self.img_list: 
            messagebox.showerror("Error", "Load images.")
            return
        self.f_menu.place_forget()
        self.f_auto.pack(fill=tk.BOTH, expand=True)
        self.lbl_prog.config(text=f"Ready ({len(self.img_list)} images)")

    def handle_auto_back(self):
        if not hasattr(self, 'is_running'): self.is_running = False
        if not hasattr(self, 'abort_requested'): self.abort_requested = False
        if self.is_running:
            print("\nOperation aborted by the user. Stopping processing...")
            self.abort_requested = True
            self.lbl_prog.config(text="Aborting...")
        else:
            self.show_menu()
        
    def show_manual(self):
        if not self.img_list: 
            messagebox.showerror("Error", "Load images.")
            return
        self.f_menu.place_forget()
        self.f_manual.pack(fill=tk.BOTH, expand=True)
        all_names = [p.name for p in self.img_list]
        self.combo_img['values'] = all_names
        self.filtered_img_list = all_names
        if self.img_list: self.combo_img.current(0); self.on_manual_sel()

    def set_factor(self, v): self.var_factor.set(f"{v:.8f}"); print(f"User generated factor: {v:.8f}")
    def open_calibrator(self): CalibrationWindow(self.root, self)
    def check_latest_version(self, event=None):
        try:
            webbrowser.open("https://github.com/InflammaHUB/CarcinoMeter/releases")
            print("Redirecting user to GitHub page.")
        except Exception as e:
            print(f"Error opening browser: {e}")
    def contact_author(self): webbrowser.open("mailto:labinflamacao@biof.ufrj.br?bcc=beacarvalho@biof.ufrj.br&subject=[CarcinoMeter]")
    def reset_app(self):
        if messagebox.askyesno("Reset", "Reset all?"):
            self.var_factor.set("0.0"); self.var_folder.set(""); self.var_ext.set(""); self.img_list = []
            self.lbl_status.config(text="Load folder."); self.show_menu(); print("User requested reset.")

    def load_folder(self):
        d = filedialog.askdirectory()
        if not d: return
        e = self.var_ext.get().replace(".", "")
        if not e:
            e = simpledialog.askstring("Ext", "Extension (jpg, png):")
            if not e: return
            self.var_ext.set(e)
        
        self.var_folder.set(d)
        print(f"User selected folder: {d}")
        print(f"User selected extension: {e}")
        self.img_list = sorted(list(Path(d).glob(f"*.{e.lower()}")) + list(Path(d).glob(f"*.{e.upper()}")))
        self.img_list = list(dict.fromkeys(self.img_list))
        if not self.img_list: 
            messagebox.showerror("Error", "No images.")
            return
        print(f"Loaded {len(self.img_list)} images.")
        self.lbl_status.config(text=f"Loaded {len(self.img_list)} images.")

    def on_combo_key(self, event):
        typed = self.combo_img.get()
        if typed == '': self.combo_img['values'] = self.filtered_img_list
        else:
            vals = [x for x in self.filtered_img_list if typed.lower() in x.lower()]
            self.combo_img['values'] = vals
            if not vals: self.combo_img.set(typed)

    def on_manual_sel(self, e=None):
        name = self.combo_img.get()
        found = next((p for p in self.img_list if p.name == name), None)
        if not found: return
        self.current_manual_path = found
        self.current_manual_data = cv2_imread_unicode(str(found))
        self.sl_bri.set(0); self.sl_con.set(1.0)
        self.update_manual()

    def update_manual(self, _=None):
        if self.current_manual_data is None: return
        img = cv2.convertScaleAbs(self.current_manual_data, alpha=self.sl_con.get(), beta=int(self.sl_bri.get()))
        self.processed_img_display = img
        self.display_img(img)

    def display_img(self, img):
        h, w = img.shape[:2]
        lw, lh = self.lbl_img.winfo_width(), self.lbl_img.winfo_height()
        if lw < 10: return
        scale = min(lw/w, lh/h)
        nw, nh = int(w*scale), int(h*scale)
        i = cv2.resize(img, (nw, nh))
        
        t = ImageTk.PhotoImage(Image.fromarray(cv2.cvtColor(i, cv2.COLOR_BGR2RGB)), master=self.root)
        self.lbl_img.config(image=t, text=""); self.lbl_img.image = t

    def resize_manual(self, e): 
        if self.processed_img_display is not None: self.display_img(self.processed_img_display)

    def measure_manual(self):
        if self.processed_img_display is None: return
        
        print(f"Manual processing started for {self.current_manual_path.name}")
        
        f = Path(self.var_folder.get())
        out = f / f"{f.name}_CarcinoMeter"
        os.makedirs(out, exist_ok=True)
        factor = self.get_safe_float(self.var_factor)
        s_bar = self.get_safe_float(self.var_scale_len)
        
        rows_list, v_img = process_spheroid_image(
            self.processed_img_display, self.current_manual_path.name, factor, out,
            save_output=True, out_color=self.var_color.get().lower(), 
            draw_scale_bar=self.var_scale_active.get(), scale_bar_mm=s_bar,
            save_clean_image=self.var_clean_img.get(),
            processing_mode="Manual", analysis_mode=self.var_mode.get().lower(),
            ui_mode=self.analysis_mode.get()
        )
        self.display_img(v_img)
        
        self.save_csv(rows_list, out, "Manual", csv_format=self.var_csv.get(), folder_name=str(f))
        print("Manual result saved.")

    def run_auto(self): 
        if not hasattr(self, 'is_running'): self.is_running = False
        if not hasattr(self, 'abort_requested'): self.abort_requested = False
        if self.is_running:
            return
            
        self.is_running = True
        self.abort_requested = False
        self.btn_start.config(state=tk.DISABLED)
        print("Batch processing initiated.")
        
        settings = {
            'folder': self.var_folder.get(),
            'mode': self.var_mode.get(),
            'color': self.var_color.get(),
            'factor': self.get_safe_float(self.var_factor),
            'scale_len': self.get_safe_float(self.var_scale_len),
            'scale_active': self.var_scale_active.get(),
            'clean_img': self.var_clean_img.get(),
            'csv_format': self.var_csv.get(),
            'ui_mode': self.analysis_mode.get()
        }
        
        self.prog['maximum'] = len(self.img_list)
        self.prog['value'] = 0
        self.lbl_prog.config(text=f"0/{len(self.img_list)}")

        threading.Thread(target=self._thread_auto, args=(settings,), daemon=True).start()
    
    def _thread_auto(self, settings):
        """
        Background worker thread tasked with orchestrating the automatic batch processing.
        Loops through all loaded directory images, processes metrics for each organoid structure,
        updates the main Tkinter GUI progress widgets using thread-safe polling hooks, and triggers 
        the authenticated database spreadsheet compilation.
        Args:
        settings (dict): Configuration mapping containing snapshot values for paths, threshold preferences, active scaling variables, and output formats.
        """
        print(f"Automatic batch started for folder: {settings['folder']}")
        
        f = Path(settings['folder'])
        out = f / f"{f.name}_CarcinoMeter"
        os.makedirs(out, exist_ok=True)
        
        rows = []
        factor = settings['factor']
        s_bar = settings['scale_len']

        def process_single_image(p):
            if self.abort_requested:
                return []
            try:
                img = cv2_imread_unicode(str(p))
                if img is None: 
                    return []
                rows_list, _ = process_spheroid_image(
                    img, p.name, factor, out,
                    out_color=settings['color'].lower(),
                    draw_scale_bar=settings['scale_active'], 
                    scale_bar_mm=s_bar,
                    save_clean_image=settings['clean_img'],
                    analysis_mode=settings['mode'].lower(),
                    ui_mode=settings['ui_mode']
                )
                return rows_list
            except Exception as e:
                print(f"Internal error processing {p.name}: {e}")
                return []
        completed = 0

        cores_count = os.cpu_count()
        if cores_count is None or cores_count <= 1:
            allocated_cores = 1
        elif cores_count > 4:
            allocated_cores = 4
        else:
            allocated_cores = 2
        with ThreadPoolExecutor(max_workers=allocated_cores) as executor:
            processing_queue = {executor.submit(process_single_image, p): p for p in self.img_list}
            
            for queue_next in as_completed(processing_queue):
                if self.abort_requested:
                    break
                    
                try:
                    queue_result = queue_next.result()
                    if queue_result:
                        rows.extend(queue_result)
                except Exception as e:
                    print(f"Error gathering result: {e}")
                
                completed += 1
                self.root.after(0, self._update_prog_gui, completed)
            
        self.save_csv(rows, out, "Auto", csv_format=settings['csv_format'], folder_name=settings['folder'])
        self.is_running = False
        self.root.after(0, lambda: self.btn_start.config(state=tk.NORMAL))
        if self.abort_requested:
            self.root.after(0, self.show_menu)
        else:
            self.root.after(0, lambda: messagebox.showinfo("Done", "Batch complete."))

    def _update_prog_gui(self, val):
        self.prog['value'] = val
        self.lbl_prog.config(text=f"{val}/{len(self.img_list)}")
    
    def run_security_audit(self):
        choice_win = tk.Toplevel(self.root)
        choice_win.title("Data Integrity Auditor")
        choice_win.geometry("380x160")
        choice_win.resizable(False, False)
        choice_win.transient(self.root)
        choice_win.grab_set()
        
        ttk.Label(choice_win, text="Select the cryptographic audit target:", font=("Arial", 10, "bold")).pack(pady=15)
        
        btn_frame = ttk.Frame(choice_win)
        btn_frame.pack(fill=tk.X, padx=20)
        
        def choose_csv():
            choice_win.destroy()
            file_selected = filedialog.askopenfilename(
                filetypes=[("CarcinoMeter CSV", "*.csv")],
                title="Select Spreadsheet File to Audit"
            )
            if file_selected:
                result_text = audit_secured_csv_file(file_selected)
                show_audit_results(
                    self.root, 
                    result_text, 
                    title=f"Spreadsheet audit executed for: {Path(file_selected).name}"
                )
                
        def choose_outputs():
            choice_win.destroy()
            folder_selected = filedialog.askdirectory(title="Select Output Folder")
            if folder_selected:
                result_text = audit_png_image_outputs(folder_selected, parent_root=self.root)
                show_audit_results(
                    self.root, 
                    result_text, 
                    title=f"Pixel validation audit executed for folder: {Path(folder_selected).name}"
                )

        ttk.Button(btn_frame, text="Audit CSV File", command=choose_csv).pack(side=tk.LEFT, expand=True, padx=5)
        ttk.Button(btn_frame, text="Audit Image Outputs", command=choose_outputs).pack(side=tk.RIGHT, expand=True, padx=5)

    def save_csv(self, rows, out_dir, suffix, csv_format, folder_name):
        """
        Merges extracted metrics into analysis files, sorts database data indices, and appends cryptographic headers prior to writing files to disk.
        """
        name = f"{Path(folder_name).name}_Analysis.csv"
        path = out_dir / name
        sep = ";" if csv_format == "BRA" else ","
        dec = "," if csv_format == "BRA" else "."
        
        if path.exists():
            try:
                # O comment='#' ignora as linhas de metadados ao ler o arquivo antigo[cite: 1]
                old = pd.read_csv(path, sep=sep, decimal=dec, comment='#', 
                                  encoding='utf-8', encoding_errors='replace',
                                  dtype={"Object_ID": str, "Analysis_Mode": str, "Processing_Type": str})
                
                if 'Image' not in old.columns:
                    alt_sep = "," if sep == ";" else ";"
                    old = pd.read_csv(path, sep=alt_sep, decimal=dec, comment='#', 
                                      encoding='utf-8', encoding_errors='replace',
                                      dtype={"Object_ID": str, "Analysis_Mode": str, "Processing_Type": str})
                
                if 'Image' in old.columns:
                    new = pd.DataFrame(rows)
                    incoming_images = new['Image'].unique()
                    old_filtered = old[~old['Image'].isin(incoming_images)]
                    final = pd.concat([old_filtered, new], ignore_index=True)
                else:
                    final = pd.concat([old, pd.DataFrame(rows)], ignore_index=True)
            except Exception as e:
                print(f"Error reading CSV: {e}")
                final = pd.DataFrame(rows)
        else:
            final = pd.DataFrame(rows)
        
        if 'Image' in final.columns and not final.empty:
            if 'Object_ID' in final.columns:
                final.sort_values(by=['Image', 'Object_ID'], inplace=True, ascending=[True, True])
            else:
                final.sort_values(by=['Image'], inplace=True, ascending=True)
            final.reset_index(drop=True, inplace=True)

        cols = [
            "Image", "Analysis_Mode", "Processing_Type", "Object_ID",
            "Area_px", "Area_mm2", "Diameter_px", "Diameter_mm", "Perimeter_px", "Perimeter_mm", 
            "Sm_Perimeter_px", "Sm_Perimeter_mm", "Height_px", "Height_mm", "Width_px", "Width_mm", 
            "Circularity", "Aspect_Ratio"
        ]
        c_valid = [c for c in cols if c in final.columns]
        final = final[c_valid]
        
        num_cols = final.select_dtypes(include=[np.number]).columns
        for col in num_cols:
            # Garante que valores nulos não quebrem a formatação
            final[col] = final[col].apply(lambda x: f"{x:.5f}".replace('.', dec) if pd.notnull(x) else "")

        try:
            csv_content = final.to_csv(index=False, sep=sep, decimal=dec, encoding='utf-8-sig').strip()
            data_signature = hashlib.sha256(csv_content.encode('utf-8')).hexdigest()
            timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            
            metadata_headers = (
                f"# Software: CarcinoMeter v{version}\n"
                f"# Source: Laboratorio de Inflamacao UFRJ\n"
                f"# Authenticated Batch Data: Processed on {timestamp} | Total Records: {len(final)}\n"
                f"# DigitalSeal: {data_signature}\n"
            )
            
            with open(path, "w", encoding="utf-8-sig", newline="") as f:
                f.write(metadata_headers + csv_content + "\n")
                
            print(f"CSV Saved: {name}")
            
        except PermissionError:
            print(f"ERROR saving CSV: Could not save data to {name}.\nPlease ensure the CSV file is NOT open in Excel.\n")
            self.root.after(0, lambda: messagebox.showerror("File Access Error", f"Could not save data to {name}.\n\nPlease ensure the CSV file is NOT open in Excel."))
        except Exception as e:
            print(f"*** ERROR saving CSV: {e} ***")

if __name__ == "__main__":
    root = tk.Tk()
    root.withdraw()
    style = None

    try:
        from ttkthemes import ThemedStyle
        style = ThemedStyle(root)
        style.set_theme("arc")
        style.configure("Accent.TButton", font=("Helvetica", 10, "bold"))

    except Exception as e:
        print(f"Theme 'arc' could not be loaded: {e}")

    try:
        app = CarcinoMeterApp(root)
        root.after(100, root.deiconify)
        root.mainloop()

    except Exception as e:
        print(f"A critical error occurred: {e}")
