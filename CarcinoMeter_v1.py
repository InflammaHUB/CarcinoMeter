# =============================================================================
# INFLAMMAHUB: CarcinoMeter
# Author: Beatriz Carvalho <beacarvalho@biof.ufrj.br>
# Description: Advanced image analysis tool for organoids and spheroids quantification.
# =============================================================================

# =============================================================================
# 1. IMPORTS & DEPENDENCIES
# =============================================================================
import os
import sys
import matplotlib.ft2font
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
from PIL import Image, ImageTk, PngImagePlugin  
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
from sklearn.decomposition import PCA
from sklearn.preprocessing import StandardScaler
import matplotlib.pyplot as plt
import seaborn as sns
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
import matplotlib.patches as patches
from tkinter import colorchooser
import CarcinoMeter_ai as ai

# =============================================================================
# 2. GLOBAL VARIABLES
# =============================================================================
version = '1.5.2'

# =============================================================================
# 3. UTILITY FUNCTIONS
# Helper functions for file I/O and system paths
# =============================================================================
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
        files = sorted(f for f in Path(folder_path).rglob("*")
            if f.is_file() and f.suffix.lower() in valid_exts)
        
        if not files:
            return "No valid images found in the selected folder."
            
        report = []
        for file_path in files:
            try:
                im = Image.open(file_path)
                info = im.info
                
                if "DigitalSeal" not in info:
                    report.append(f"{file_path.relative_to(folder_path)}: UNPROTECTED (Data integrity compromised)")
                    continue
                    
                saved_seal = info["DigitalSeal"]
                raw_pixels = im.tobytes()
                current_seal = hashlib.sha256(raw_pixels).hexdigest()
                
                if current_seal == saved_seal:
                    report.append(f"{file_path.relative_to(folder_path)}: VALID (Authentic pixel data)")
                else:
                    report.append(f"{file_path.relative_to(folder_path)}: VIOLATED (Data integrity compromised)")
            except Exception as e:
                report.append(f"{file_path.relative_to(folder_path)}: ERROR (Could not read image metadata: {e})")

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
        self.log_file_path = getattr(file_handle, 'name', None) if file_handle else None
        self.is_destroyed = False
        self.after_id = None
        
        try:
            if self.text_widget and self.text_widget.winfo_exists():
                self.after_id = self.text_widget.after(100, self.process_queue)
        except Exception:
            pass

    def stop(self):
        self.is_destroyed = True
        if self.after_id and self.text_widget:
            try:
                self.text_widget.after_cancel(self.after_id)
            except Exception:
                pass
            self.after_id = None

    def emit(self, record):
        if self.is_destroyed:
            return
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
        if self.is_destroyed:
            return
        if msg.strip() or "_" in msg: 
            self.log_queue.put(msg.rstrip())
            self.write_to_file(msg.rstrip())
    
    def flush(self): 
        if self.file_handle:
            try:
                self.file_handle.flush()
            except Exception:
                pass

    def write_to_file(self, msg):
        if self.file_handle:
            try:
                self.file_handle.write(f"{msg}\n")
                self.file_handle.flush()
            except Exception:
                pass

    def process_queue(self):
        if self.is_destroyed:
            return
        try:
            if not self.text_widget or not self.text_widget.winfo_exists():
                self.is_destroyed = True
                return

            while not self.log_queue.empty():
                msg = self.log_queue.get_nowait()
                self.text_widget.config(state=tk.NORMAL)
                self.text_widget.insert(tk.END, msg + "\n")
                self.text_widget.see(tk.END)
                self.text_widget.config(state=tk.DISABLED)

        except (queue.Empty, tk.TclError):
            pass
        except Exception:
            return
        finally:
            if not self.is_destroyed:
                try:
                    if self.text_widget and self.text_widget.winfo_exists():
                        self.after_id = self.text_widget.after(100, self.process_queue)
                except (tk.TclError, Exception):
                    self.is_destroyed = True

# =============================================================================
# 5. CORE IMAGE PROCESSING LOGIC
# The main objective of the application: detects and measures spheroids
# =============================================================================
def process_spheroid_image(
        img_origin, file_origin, mm_per_pixel, output_base_dir, 
        save_output=True, out_color="color", 
        draw_scale_bar=True, scale_bar_mm=1.0, 
        save_clean_image=True, 
        processing_mode="Automatic", analysis_mode="brightfield", 
        ui_mode="Isolated Spheroid (One per image)", denoise_filter="bilateral", 
        ai_model=None, save_mask_image=False
        ):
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
    if ai_model is not None:
        used_filter_label = ai_model.get_filter_label()
        thresh_sphe = ai_model.predict_mask(img_origin)
        contours_sphe, _ = cv2.findContours(thresh_sphe, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    else:
        small_gray = cv2.resize(gray_sphe, (w // 10, h // 10), interpolation=cv2.INTER_LINEAR)
        small_bg = cv2.GaussianBlur(small_gray, (0, 0), sigmaX=15, sigmaY=15)
        background = cv2.resize(small_bg, (w, h), interpolation=cv2.INTER_LINEAR)
        flatfield = cv2.divide(gray_sphe, background, scale=255)
        if str(denoise_filter).lower() == "gaussian":
            used_filter_label = "Gaussian"
            blur_sphe = cv2.GaussianBlur(flatfield, (9, 9), 0)
        else:
            used_filter_label = "Bilateral"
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
    
    min_area = 2500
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
            roughness = (perimeter_px / smooth_perimeter_px if smooth_perimeter_px > 0 else 0)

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

            row_result = {"Image": file_origin, "Analysis_Mode": ui_mode, "Processing_Type": processing_mode, "Filter": used_filter_label, "Object_ID": "01", "Area_px": area_px}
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
            row_result["Roughness"] = roughness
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
            rows_list.append({"Image": file_origin, "Analysis_Mode": ui_mode, "Object_ID": "None", "Filter": used_filter_label, "Processing_Mode": processing_mode, "Area_px": 0})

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
                roughness = (perimeter_px / smooth_perimeter_px if smooth_perimeter_px > 0 else 0)          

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

                row_result = {"Image": file_origin, "Analysis_Mode": ui_mode, "Processing_Type": processing_mode, "Filter": used_filter_label, "Object_ID": obj_id, "Area_px": area_px}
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
                row_result["Roughness"] = roughness
                row_result["Aspect_Ratio"] = aspect_ratio
                rows_list.append(row_result)
        else:
            if save_output: log_buffer.append("No organoids detected in scanning.")
            rows_list.append({"Image": file_origin, "Analysis_Mode": ui_mode, "Object_ID": "None", "Filter": used_filter_label, "Processing_Mode": processing_mode, "Area_px": 0})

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
        img2_fmt = detail_font_style(img2, "AI Mask" if ai_model is not None else "Threshold")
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
            clean_dir = os.path.join(output_base_dir, "Clean")
            os.makedirs(clean_dir, exist_ok=True)
            clean_full_path = os.path.join(clean_dir, f"{name_base}_clean.png")
            cv2_imwrite_unicode(clean_full_path, clean_img)
            inject_png_metadata(clean_full_path, "Clean isolated spheroid segment with anchored scale bar.")

        if save_mask_image:
            mask_dir = os.path.join(output_base_dir, "Mask")
            os.makedirs(mask_dir, exist_ok=True)
            mask_full_path = os.path.join(mask_dir, f"{name_base}_mask.png")
            cv2_imwrite_unicode(mask_full_path, thresh_sphe)
            mask_source = f"({used_filter_label})" if ai_model is not None else f"Threshold ({used_filter_label})"
            inject_png_metadata(mask_full_path, f"Binary segmentation mask generated via {mask_source}.")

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
# 7. STATISTICAL BIOANALYSIS
# =============================================================================
def load_and_group_carcinometer_sheets(file_paths):
  """Validates, loads, and standardizes multiple CarcinoMeter spreadsheets into a single consolidated DataFrame."""
  print("=== AUDITING SELECTED SPREADSHEETS ===")
  for file_path in file_paths:
    path_obj = Path(file_path).resolve()
    msg = audit_secured_csv_file(str(path_obj))
    if "SUCCESS" not in msg:
      print(f"[ABORTED] Security violation in file: {path_obj.name} -> {msg}")
      raise ValueError(
          f"Security audit failed for '{path_obj.name}'.\n"
          f"Reason: {msg}\n"
          "Please re-run the image analysis in CarcinoMeter to generate an authentic dataset.")
    print(f"[OK] {path_obj.name}: Authenticated.")

  processed_dfs = []
  used_pixel_units = False

  for file_path in file_paths:
    p_obj = Path(file_path).resolve()
    file_name = p_obj.name
    sep = ";"
    dec = ","
    df = pd.read_csv(
        p_obj,
        comment="#",
        sep=sep,
        decimal=dec,
        encoding="utf-8-sig",
        dtype={"Object_ID": str},
    )

    if "Image" not in df.columns:
      alt_sep = "," if sep == ";" else ";"
      alt_dec = "." if sep == "," else ","
      df = pd.read_csv(
          p_obj,
          comment="#",
          sep=alt_sep,
          decimal=alt_dec,
          encoding="utf-8-sig",
          dtype={"Object_ID": str},
      )

    if "Spreadsheet" in df.columns:
        df["Spreadsheet"] = df["Spreadsheet"].fillna(file_name)
    else:
        df["Spreadsheet"] = file_name
    has_valid_mm = False
    if "Area_mm2" in df.columns:
        area_raw = df["Area_mm2"].astype(str).str.replace(",", ".", regex=False)
        area_num = pd.to_numeric(area_raw, errors="coerce")
        if area_num.notnull().any() and (area_num > 0).any():
            has_valid_mm = True
    elif "Area" in df.columns:
        area_raw = df["Area"].astype(str).str.replace(",", ".", regex=False)
        area_num = pd.to_numeric(area_raw, errors="coerce")
        if area_num.notnull().any() and (area_num > 0).any():
            has_valid_mm = True

    cols_map = {
        "Image": "Image",
        "Spreadsheet": "Spreadsheet",
        "Processing_Type": "Processing_Type",
        "Filter": "Filter",
        "Object_ID": "Object_ID",
        "Circularity": "Circularity",
        "Roughness": "Roughness",
        "Aspect_Ratio": "Aspect_Ratio",
    }

    if "Area" in df.columns:
        cols_map["Area"] = "Area"
        if "Perimeter" in df.columns:
            cols_map["Perimeter"] = "Perimeter"
    elif has_valid_mm:
        cols_map["Area_mm2"] = "Area"
        cols_map["Perimeter_mm"] = "Perimeter"
    else:
        used_pixel_units = True
        cols_map["Area_px"] = "Area"
        cols_map["Perimeter_px"] = "Perimeter"

    extra_metadata = {
        "Group": "Group",
        "Treatment": "Treatment",
        "Time": "Time",
    }
    cols_map.update(extra_metadata)

    valid_cols = [c for c in cols_map.keys() if c in df.columns]
    df_filtered = df[valid_cols].rename(columns=cols_map)
    processed_dfs.append(df_filtered)

  master_df = pd.concat(processed_dfs, ignore_index=True)

  if "Filter" not in master_df.columns:
    master_df["Filter"] = "Bilateral"
  else:
    master_df["Filter"] = master_df["Filter"].fillna("Bilateral")

  if used_pixel_units:
    print("\n[WARNING] One or more spreadsheets lacked pixel-to-mm calibration factors.")
    print("Metrics for uncalibrated images were calculated in Pixels (px).\n")
  else:
    print("\n[SUCCESS] All datasets compiled successfully using Millimeters(mm).\n")

  raw_bytes = master_df.to_csv(index=False).encode("utf-8")
  master_df.attrs["DigitalSeal"] = hashlib.sha256(raw_bytes).hexdigest()

  return master_df

def apply_group_mapping(master_df, mapping_dict):
  """Applies structured factor assignments and constructs combined 'Group' labels."""
  df = master_df.copy()
  df["Group"] = None
  df["Treatment"] = None
  df["Time"] = None
  df["Experiment"] = None
  lookup_map = {}
  for entry_key, meta in mapping_dict.items():
    treatment = meta.get("Treatment", "Unknown_Treatment").strip()
    time_raw = meta.get("Time", None)
    exp_val = meta.get("Experiment", "").strip()

    if time_raw and str(time_raw).strip():
      time_point = str(time_raw).strip()
      group_name = f"{treatment}_{time_point}"
    else:
      time_point = ""
      group_name = treatment
    identifiers = meta.get("identifiers", [])

    for img, sheet, obj_id in identifiers:
      lookup_map[(str(img), str(sheet), str(obj_id))] = {
          "Group": group_name,
          "Treatment": treatment,
          "Time": time_point,
          "Experiment": exp_val,
      }

  for idx, row in df.iterrows():
    key = (
        str(row["Image"]),
        str(row["Spreadsheet"]),
        str(row["Object_ID"]),
    )
    if key in lookup_map:
      df.at[idx, "Group"] = lookup_map[key]["Group"]
      df.at[idx, "Treatment"] = lookup_map[key]["Treatment"]
      df.at[idx, "Time"] = lookup_map[key]["Time"]
      df.at[idx, "Experiment"] = lookup_map[key]["Experiment"]

  unassigned_mask = df["Group"].isna()
  cleaned_df = df[~unassigned_mask].copy()
  cleaned_df.reset_index(drop=True, inplace=True)

  base_cols = [
      "Image",
      "Spreadsheet",
      "Processing_Type",
      "Filter",
      "Object_ID",
      "Experiment",
      "Group",
      "Treatment",
      "Time",
  ]
  metric_cols = [c for c in cleaned_df.columns if c not in base_cols]
  cleaned_df = cleaned_df[base_cols + metric_cols]
  raw_bytes = cleaned_df.to_csv(index=False).encode("utf-8")
  cleaned_df.attrs["DigitalSeal"] = hashlib.sha256(raw_bytes).hexdigest()

  print(
      f"\n[SUCCESS] Metadata mapping complete. Active samples:"
      f" {len(cleaned_df)}"
  )
  return cleaned_df

def save_secured_dataframe(df, file_path, csv_format="USA"):
    """
    Exports a pandas DataFrame into an authenticated CSV file embedded with cryptographic SHA-256 signatures.

    Args:
        df (pandas.DataFrame): The morphometric or PCA dataset to export.
        file_path (str/Path): Destination path for the output CSV file.
        csv_format (str): Regional CSV standard ('USA' for comma/dot or 'BRA' for semicolon/comma).
    """

    sep = ";" if csv_format == "BRA" else ","
    dec = "," if csv_format == "BRA" else "."

    df_to_save = df.copy()
    num_cols = df_to_save.select_dtypes(include=[np.number]).columns
    for col in num_cols:
        df_to_save[col] = df_to_save[col].apply(lambda x: f"{x:.5f}".replace('.', dec) if pd.notnull(x) else "")

    csv_content = df_to_save.to_csv(index=False, sep=sep, decimal=dec, encoding='utf-8-sig').strip()
    data_signature = hashlib.sha256(csv_content.encode('utf-8')).hexdigest()
    timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    metadata_headers = (
        f"# Software: CarcinoMeter v{version}\n"
        f"# Source: Laboratorio de Inflamacao UFRJ\n"
        f"# Authenticated Data: Processed on {timestamp} | Records: {len(df_to_save)}\n"
        f"# DigitalSeal: {data_signature}\n"
    )

    with open(file_path, "w", encoding="utf-8-sig", newline="") as f:
        f.write(metadata_headers + csv_content + "\n")

def compute_spheroid_pca(cleaned_df, features=None):
  """Standardizes morphometric metrics and computes PCA (PC1 & PC2)."""
  df = cleaned_df.copy()
  if features is None:
    target_features = [
        "Area",
        "Circularity",
        "Roughness",
        "Aspect_Ratio",
    ]
    features = [c for c in target_features if c in cleaned_df.columns and cleaned_df[c].notna().all()]

  if len(features) < 2:
    raise ValueError(
        f"Insufficient morphometric features for PCA. Found: {features}"
    )

  scaler = StandardScaler()
  x_scaled = scaler.fit_transform(df[features])

  pca_model = PCA(n_components=2)
  pca_coords = pca_model.fit_transform(x_scaled)
  loadings_matrix = pca_model.components_.T

  circ_idx = features.index("Circularity")
  if loadings_matrix[circ_idx, 0] > 0:
    pca_coords[:, 0] *= -1
    loadings_matrix[:, 0] *= -1

  df["PC1"] = pca_coords[:, 0]
  df["PC2"] = pca_coords[:, 1]

  exp_var = pca_model.explained_variance_ratio_

  loadings_df = pd.DataFrame(loadings_matrix, index=features, columns=["PC1_Loading", "PC2_Loading"])
  loadings_df.index.name = "Feature"

  print("--- PCA CALCULATION SUMMARY ---")
  print(
      f"Explained Variance: PC1 = {exp_var[0]*100:.2f}% | PC2 ="
      f" {exp_var[1]*100:.2f}% | Total = {(exp_var[0]+exp_var[1])*100:.2f}%\n"
  )
  print("--- PCA VARIABLE LOADINGS (WEIGHTS) ---")
  print(loadings_df.round(4).to_string())
  print("-" * 40 + "\n")

  df.attrs["explained_variance_ratio"] = exp_var.tolist()
  raw_bytes = df.to_csv(index=False).encode("utf-8")
  df.attrs["DigitalSeal"] = hashlib.sha256(raw_bytes).hexdigest()

  return df, pca_model, scaler, loadings_df

def run_full_spheroid_pipeline(pca_df, loadings_df=None, control_group=None, save_plots=True, output_dir=".", exp_name="Spheroid_Analysis", csv_format="USA"):
  """
    Executes the analytical pipeline, generating trajectory maps, confidence ellipses, clustermaps, and authenticated reports.

    Args:
        pca_df (pandas.DataFrame): Processed DataFrame containing computed principal component scores (PC1, PC2).
        loadings_df (pandas.DataFrame, optional): Feature weights/loadings matrix derived from PCA.
        control_group (str, optional): Reference baseline treatment for kinetic delta normalization.
        save_plots (bool): Whether to export high-resolution publication figures to disk.
        output_dir (str/Path): Destination folder for output artifacts.
        exp_name (str): Experiment prefix identifier for file naming.
        csv_format (str): CSV delimiter and decimal formatting profile.

    Returns:
        pandas.DataFrame: The consolidated dataset enriched with analytical coordinates and signatures.
    """
  df = pca_df.copy()
  out_path = Path(output_dir)
  out_path.mkdir(parents=True, exist_ok=True)

  if loadings_df is not None:
      loadings_path = out_path / "PCA_Loadings.txt"
      exp_var = df.attrs.get("explained_variance_ratio", None)
      var_summary = ""
      if exp_var is not None and len(exp_var) >= 2:
          pc1_pct = float(exp_var[0]) * 100.0
          pc2_pct = float(exp_var[1]) * 100.0
          cum_pct = pc1_pct + pc2_pct
          var_summary = (
              "Explained Variance Summary:\n"
              f"  PC1: {pc1_pct:.2f}%\n"
              f"  PC2: {pc2_pct:.2f}%\n"
              f"  Cumulative (PC1 + PC2): {cum_pct:.2f}%\n\n"
              )
      header = (
          "============================================================\n"
          "             CARCINOMETER: PCA VARIABLE LOADINGS            \n"
          f"Generated on: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
          "============================================================\n\n"
          f"{var_summary}"
          "Feature weights (contributions) for PC1 and PC2:\n\n"
      )
      try:
          with open(loadings_path, "w", encoding="utf-8") as f:
              f.write(header + loadings_df.round(5).to_string() + "\n")
          print(f"[SUCCESS] PCA Loadings report saved to: {loadings_path}\n")
      except Exception as e:
          print(f"[WARNING] Failed to save PCA Loadings report: {e}\n")

      if save_plots:
          import matplotlib
          prev_backend = matplotlib.get_backend()
          try:
              plt.switch_backend("Agg")
          except Exception:
              prev_backend = None 
          fig = None
          try:
              print("[PLOT] Rendering PCA_Loadings_Plot.png...")
              fig, axes = plt.subplots(1, 2, figsize=(10, 4), dpi=300, sharey=True)
              loadings_df["PC1_Loading"].plot(kind="barh", ax=axes[0], color="#2b5c8f")
              axes[0].set_title("PC1 Loadings (Weights)", fontweight="bold")
              axes[0].axvline(0, color="gray", linestyle="--", linewidth=0.8)
              axes[0].set_xlabel("Contribution / Weight")
              loadings_df["PC2_Loading"].plot(kind="barh", ax=axes[1], color="#e07a5f")
              axes[1].set_title("PC2 Loadings (Weights)", fontweight="bold")
              axes[1].axvline(0, color="gray", linestyle="--", linewidth=0.8)
              axes[1].set_xlabel("Contribution / Weight")

              plt.tight_layout()
              fig_path = out_path / "PCA_Loadings_Plot.png"
              fig.savefig(fig_path, bbox_inches="tight")
              inject_png_metadata(fig_path, "PCA Variable Loadings plot.")
              print("[PLOT] PCA_Loadings_Plot.png saved.")
          except Exception as e:
              print(f"[WARNING] Error rendering PCA_Loadings_Plot.png: {e}")
          finally:
              if fig is not None:
                  plt.close(fig)
              if prev_backend and prev_backend.lower() != "agg":
                  try:
                      plt.switch_backend(prev_backend)
                  except Exception:
                      pass

  df["Time_Num"] = (
      df["Time"].astype(str).str.replace(",", ".", regex=False)
      .str.extract(r"(\d+(?:\.\d+)?)")[0].astype(float).fillna(0)
  )

  if control_group and control_group in df["Treatment"].values:
    ctrl_df = df[df["Treatment"] == control_group]
    min_time = ctrl_df["Time_Num"].min()
    ctrl_t0_values = ctrl_df[ctrl_df["Time_Num"] == min_time]["PC1"]

    if not ctrl_t0_values.empty:
      baseline_mean = ctrl_t0_values.mean()
      df["Delta_PC1_T0"] = df["PC1"] - baseline_mean
      print(f"[NORMALIZATION] Baseline anchored to '{control_group}' at Time {min_time} (Mean PC1 = {baseline_mean:.4f})\n")

  sns.set_theme(style="ticks", palette="deep")
  x_pad = (df["PC1"].max() - df["PC1"].min()) * 0.1
  y_pad = (df["PC2"].max() - df["PC2"].min()) * 0.1
  x_limits = (df["PC1"].min() - x_pad, df["PC1"].max() + x_pad)
  y_limits = (df["PC2"].min() - y_pad, df["PC2"].max() + y_pad)
  unique_trts = sorted([t for t in df["Treatment"].dropna().unique().tolist() if str(t)])
  palette = sns.color_palette("deep", n_colors=max(1, len(unique_trts)))
  trt_colors = dict(zip(unique_trts, palette))

  if save_plots:
    import matplotlib
    prev_backend = matplotlib.get_backend()
    try:
      plt.switch_backend("Agg")
    except Exception:
      prev_backend = None

    try:
      # Plot 1: PCA Global Trajectory Plot
      fig = None
      try:
        print("[PLOT] Rendering PCA_Trajectory_Map.png...")
        fig, ax = plt.subplots(figsize=(9, 7), dpi=300)
        sns.scatterplot(
            data=df,
            x="PC1",
            y="PC2",
            hue="Treatment",
            alpha=0.15,
            s=40,
            legend=False,
            ax=ax
        )

        centroids = (
            df.groupby(["Treatment", "Time", "Time_Num"], as_index=False)[["PC1", "PC2"]]
            .mean()
            .sort_values("Time_Num")
        )
        for trt, group in centroids.groupby("Treatment"):
            c = trt_colors.get(trt, "#1f77b4")
            pts = group[["PC1", "PC2", "Time"]].values
            ax.scatter(
                group["PC1"],
                group["PC2"],
                color=c,
                s=120,
                edgecolor="black",
                linewidth=1.2,
                zorder=4,
                label=trt
            )
            for i in range(len(pts) - 1):
                p_start = pts[i]
                p_end = pts[i+1]
                ax.annotate(
                    "",
                    xy=(p_end[0], p_end[1]),
                    xytext=(p_start[0], p_start[1]),
                    arrowprops=dict(
                        arrowstyle="-|>",
                        color=c,
                        lw=2.2,
                        mutation_scale=15,
                        linestyle="-",
                        alpha=0.85
                    ),
                    zorder=3
                )
            for row in pts:
                ax.scatter(row[0], row[1], color=c, s=280, edgecolor="black", linewidth=1.2, zorder=4)
                time_label = str(row[2]).replace("Day ", "D").replace("day", "D")
                ax.text(
                    row[0],
                    row[1],
                    time_label,
                    fontsize=7,
                    fontweight="bold",
                    color="white",
                    ha="center",
                    va="center",
                    zorder=5
                )

        ax.axvline(0, color="gray", linestyle="--", linewidth=0.8, alpha=0.7)
        ax.axhline(0, color="gray", linestyle="--", linewidth=0.8, alpha=0.7)
        ax.set_xlim(x_limits)
        ax.set_ylim(y_limits)
        ax.set_title("Morphological Trajectory Map", fontsize=13, fontweight="bold")
        ax.set_xlabel("PC1 Score (Morphological Index)")
        ax.set_ylabel("PC2 Score")
        ax.legend(bbox_to_anchor=(1.05, 1), loc='upper left', title="Treatments")
        sns.despine()

        fig_path = out_path / "PCA_Trajectory_Map.png"
        fig.savefig(fig_path, bbox_inches="tight")
        inject_png_metadata(fig_path, "Morphological Trajectory Map with Centroid Vectors.")
        print("[PLOT] PCA_Trajectory_Map.png saved.")
      except Exception as e:
        print(f"[WARNING] Error rendering PCA_Trajectory_Map.png: {e}")
      finally:
        if fig is not None:
          plt.close(fig)

      # Plot 2: PCA Confidence Ellipses & Biplot Vectors
      fig = None
      try:
        print("[PLOT] Rendering PCA_Confidence_Ellipses.png...")
        fig, ax = plt.subplots(figsize=(9.5, 7.5), dpi=300)
        sns.scatterplot(
            data=df,
            x="PC1",
            y="PC2",
            hue="Treatment",
            hue_order=unique_trts,
            palette=trt_colors,
            s=50,
            edgecolor="black",
            linewidth=0.5,
            alpha=0.8,
            ax=ax
        )

        for trt in unique_trts:
            sub = df[df["Treatment"] == trt]
            c = trt_colors.get(trt, "#1f77b4")
            draw_confidence_ellipse(sub["PC1"], sub["PC2"], ax, edgecolor=c, linewidth=2.0, alpha=0.9, linestyle="-")

        if loadings_df is not None:
            scale_pc1 = max(abs(df["PC1"].min()), abs(df["PC1"].max())) * 0.75
            scale_pc2 = max(abs(df["PC2"].min()), abs(df["PC2"].max())) * 0.75

            for feat, row in loadings_df.iterrows():
                col_pc1 = "PC1_Loading" if "PC1_Loading" in row else "PC1"
                col_pc2 = "PC2_Loading" if "PC2_Loading" in row else "PC2"
                lx = row[col_pc1] * scale_pc1
                ly = row[col_pc2] * scale_pc2
                ax.annotate(
                    "",
                    xy=(lx, ly),
                    xytext=(0, 0),
                    arrowprops=dict(arrowstyle="->", color="#B22222", lw=1.8, mutation_scale=12),
                    zorder=6
                )
                ax.text(
                    lx * 1.12,
                    ly * 1.12,
                    str(feat),
                    color="#800000",
                    fontsize=8.5,
                    fontweight="bold",
                    ha="center",
                    va="center",
                    zorder=7,
                    bbox=dict(boxstyle="round,pad=0.2", facecolor="white", edgecolor="#B22222", alpha=0.85, lw=0.6)
                )

        ax.axvline(0, color="gray", linestyle="--", linewidth=0.8, alpha=0.7)
        ax.axhline(0, color="gray", linestyle="--", linewidth=0.8, alpha=0.7)
        ax.set_xlim(x_limits)
        ax.set_ylim(y_limits)
        ax.set_title("PCA 95% Confidence Ellipses & Biplot Loadings", fontsize=13, fontweight="bold")
        ax.set_xlabel("PC1 Score (Morphological Index)")
        ax.set_ylabel("PC2 Score")
        ax.legend(bbox_to_anchor=(1.05, 1), loc='upper left', title="Treatments")
        sns.despine()

        fig_path = out_path / "PCA_Confidence_Ellipses.png"
        fig.savefig(fig_path, bbox_inches="tight")
        inject_png_metadata(fig_path, "PCA 95% Confidence Ellipses Biplot.")
        print("[PLOT] PCA_Confidence_Ellipses.png saved.")
      except Exception as e:
        print(f"[WARNING] Error rendering PCA_Confidence_Ellipses.png: {e}")
      finally:
        if fig is not None:
          plt.close(fig)

      # Plot 3: Hierarchical Clustered Heatmap
      feat_cols = [c for c in ["Area", "Perimeter", "Circularity", "Roughness", "Aspect_Ratio"] if c in df.columns]
      if len(feat_cols) >= 2:
        g = None
        try:
          print("[PLOT] Rendering PCA_Hierarchical_Heatmap.png...")
          for col in feat_cols:
            df[col] = pd.to_numeric(df[col].astype(str).str.replace(",", ".", regex=False),errors="coerce")
          if "Time_Num" not in df.columns and "Time" in df.columns:
              df["Time_Num"] = df["Time"].astype(str).str.replace(",", ".", regex=False).str.extract(r"(\d+(?:\.\d+)?)")[0].astype(float).fillna(0)
          grouped = df.groupby(["Treatment", "Time", "Time_Num"])[feat_cols].mean().reset_index()
          grouped = grouped.sort_values(by=["Treatment", "Time_Num"])
          grouped["Condition"] = grouped["Treatment"].astype(str) + " (" + grouped["Time"].astype(str) + ")"
          mat_data = grouped.set_index("Condition")[feat_cols]
          if len(mat_data) >= 2:
              z_means = (mat_data - mat_data.mean()) / mat_data.std().replace(0, 1)
              g = sns.clustermap(
                  z_means,
                  row_cluster=False,
                  col_cluster=True,
                  cmap="vlag",
                  figsize=(8.5, 7.5),
                  dendrogram_ratio=(0.15, 0.2),
                  cbar_pos=(0.02, 0.8, 0.03, 0.15),
                  linewidths=0.5,
                  yticklabels=True,
                  xticklabels=True
              )
              g.ax_heatmap.set_title("Hierarchical Morphological ClusterMap", fontsize=12, fontweight="bold", pad=20)
              g.ax_heatmap.set_xlabel("Morphometric Features")
              g.ax_heatmap.set_ylabel("Experimental Conditions")

              fig_path = out_path / "PCA_Hierarchical_Heatmap.png"
              g.savefig(fig_path, bbox_inches="tight")
              inject_png_metadata(fig_path, "Hierarchical Clustering Heatmap.")
              print("[PLOT] PCA_Hierarchical_Heatmap.png saved.")
          else:
              print("[INFO] Skipped PCA_Hierarchical_Heatmap.png (fewer than 2 conditions).")
        except Exception as e:
          print(f"[WARNING] Error rendering PCA_Hierarchical_Heatmap.png: {e}")
        finally:
          if g is not None and getattr(g, "figure", None) is not None:
              plt.close(g.figure)
    finally:
      if prev_backend and prev_backend.lower() != "agg":
        try:
          plt.switch_backend(prev_backend)
        except Exception:
          pass

  final_df = df.copy()
  raw_bytes = final_df.to_csv(index=False).encode("utf-8")
  final_df.attrs["DigitalSeal"] = hashlib.sha256(raw_bytes).hexdigest()

  audit_csv_path = out_path / f"{exp_name}_Analysis.csv"
  print(f"[CSV] Exporting {audit_csv_path}...")
  save_secured_dataframe(final_df, audit_csv_path, csv_format=csv_format)
  print(f"[SUCCESS] Audit spreadsheet exported to: {audit_csv_path}\n")

  return final_df

def draw_confidence_ellipse(x, y, ax, n_std=2.4477, facecolor='none', **kwargs):
    """
    Draws a 95% confidence ellipse based on the covariance matrix (chi2 2-DOF at 95% = 2.4477).
    """
    if len(x) < 3:
        return None

    cov = np.cov(x, y)
    vals, vecs = np.linalg.eigh(cov)
    order = vals.argsort()[::-1]
    vals, vecs = vals[order], vecs[:, order]

    theta = np.degrees(np.arctan2(*vecs[:, 0][::-1]))
    w, h = 2 * n_std * np.sqrt(np.maximum(vals, 1e-6))
    
    ellipse = patches.Ellipse(
        xy=(np.mean(x), np.mean(y)),
        width=w,
        height=h,
        angle=theta,
        facecolor=facecolor,
        **kwargs
    )
    return ax.add_patch(ellipse)

# =============================================================================
# 8. INTERACTIVE MATRIX EDITOR CLASS
# =============================================================================
class MatrixEditorWindow(tk.Toplevel):
    """
    Interactive graphical matrix compositor for multi-condition temporal kinetics.
    Provides canvas panning, dynamic scale recalculation, image offset/contrast adjustments, 
    and high-resolution images compilation.
    """

    def __init__(self, parent, app_instance, grid_data, trts, times, audit_records, mode="median", candidates=None):
        super().__init__(parent)
        title_suffix = "Median PC1" if mode == "median" else "Free Manual Choice"
        self.title(f"Kinetics Matrix Customizer ({title_suffix})")
        self.geometry("1100x780")
        self.transient(parent)
        self.grab_set()

        self.app = app_instance
        self.grid_data = grid_data
        self.trts = trts
        self.times = times
        self.audit_records = audit_records
        self.mode = mode
        self.candidates = candidates or {}

        palette_defaults = ["#FF1493", "#1E90FF", "#32CD32", "#FF8C00", "#9370DB", "#FFD700", "#00CED1"]
        self.trt_colors = {trt: palette_defaults[i % len(palette_defaults)] for i, trt in enumerate(self.trts)}

        # Cell editing states
        self.cell_states = {}
        for trt in self.trts:
            for t_val in self.times:
                self.cell_states[(trt, t_val)] = {"dx": 0, "dy": 0, "bri": 0, "con": 1.0}

        self.zoom_factor = tk.DoubleVar(value=0.55)
        self.active_cell = None
        self.drag_start = None
        self._build_ui()
        self.redraw_matrix()

    def _build_ui(self):
        top_bar = ttk.Frame(self, padding=8)
        top_bar.pack(fill=tk.X)

        ttk.Label(top_bar, text="Global Zoom:").pack(side=tk.LEFT, padx=5)
        self.slider_zoom = ttk.Scale(top_bar, from_=1.0, to=0.20, variable=self.zoom_factor, command=lambda e: self.redraw_matrix())
        self.slider_zoom.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)

        ttk.Button(top_bar, text="Reset Positions", command=self.reset_offsets).pack(side=tk.LEFT, padx=5)
        ttk.Button(top_bar, text="Save High-Res Matrix (PNG)", style="Accent.TButton", command=self.export_matrix_png).pack(side=tk.RIGHT, padx=5)
        ttk.Button(top_bar, text="Reorder Treatments", command=self.open_reorder_window).pack(side=tk.LEFT, padx=5)

        canvas_container = ttk.Frame(self)
        canvas_container.pack(fill=tk.BOTH, expand=True)

        self.canvas = tk.Canvas(canvas_container, bg="#222", highlightthickness=0)
        self.scroll_y = ttk.Scrollbar(canvas_container, orient=tk.VERTICAL, command=self.canvas.yview)
        self.scroll_x = ttk.Scrollbar(canvas_container, orient=tk.HORIZONTAL, command=self.canvas.xview)
        self.canvas.configure(xscrollcommand=self.scroll_x.set, yscrollcommand=self.scroll_y.set)

        self.scroll_y.pack(side=tk.RIGHT, fill=tk.Y)
        self.scroll_x.pack(side=tk.BOTTOM, fill=tk.X)
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.canvas.bind("<Button-1>", self.on_click_canvas)
        self.canvas.bind("<B1-Motion>", self.on_drag_canvas)
        self.canvas.bind("<ButtonRelease-1>", lambda e: setattr(self, 'drag_start', None))
        self.canvas.bind("<Double-Button-1>", self.on_double_click_cell)

        def _on_mousewheel(event):
            try:
                if not self.canvas.winfo_exists():
                    return
                if event.state & 0x0001:  # Horizontal Scroll
                    self.canvas.xview_scroll(int(-1 * (event.delta / 120)), "units")
                else:  # Vertical Scroll
                    self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
            except Exception:
                pass

        self.canvas.bind("<MouseWheel>", _on_mousewheel)
        self.canvas.bind("<Enter>", lambda e: self.canvas.focus_set())

        bottom_bar = ttk.Frame(self, padding=5)
        bottom_bar.pack(fill=tk.X)
        mode_hint = "• Double-click any image to change spheroid (dropdown) and adjust Brightness/Contrast." if self.mode == "manual" else "• Double-click an image to adjust Brightness & Contrast."
        ttk.Label(bottom_bar, text=f"• Click & Drag on any image to center the spheroid | Shift+Wheel to scroll horizontally.\n{mode_hint}", font=("Arial", 8, "italic"), foreground="gray").pack(side=tk.LEFT)

    def open_reorder_window(self):
        win_reorder = tk.Toplevel(self)
        win_reorder.title("Reorder Treatments")
        win_reorder.geometry("320x350")
        win_reorder.transient(self)
        win_reorder.grab_set()

        ttk.Label(win_reorder, text="Arrange Treatment Order (Top to Bottom):", font=("Arial", 9, "bold")).pack(padx=10, pady=(10, 5), anchor="w")

        frame_lb = ttk.Frame(win_reorder)
        frame_lb.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

        lb = tk.Listbox(frame_lb, selectmode=tk.SINGLE, font=("Arial", 10))
        lb.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        for t in self.trts:
            lb.insert(tk.END, t)
        lb.select_set(0)

        btn_box = ttk.Frame(frame_lb)
        btn_box.pack(side=tk.RIGHT, fill=tk.Y, padx=(5, 0))

        def move_up():
            idx = lb.curselection()
            if not idx or idx[0] == 0: return
            i = idx[0]
            val = lb.get(i)
            lb.delete(i)
            lb.insert(i - 1, val)
            lb.select_set(i - 1)

        def move_down():
            idx = lb.curselection()
            if not idx or idx[0] == lb.size() - 1: return
            i = idx[0]
            val = lb.get(i)
            lb.delete(i)
            lb.insert(i + 1, val)
            lb.select_set(i + 1)

        ttk.Button(btn_box, text="▲ Up", width=8, command=move_up).pack(pady=5)
        ttk.Button(btn_box, text="▼ Down", width=8, command=move_down).pack(pady=5)

        def confirm():
            self.trts = list(lb.get(0, tk.END))
            win_reorder.destroy()
            self.redraw_matrix()

        ttk.Button(win_reorder, text="Apply Order", style="Accent.TButton", command=confirm).pack(pady=10)

    def reset_offsets(self):
        for k in self.cell_states:
            self.cell_states[k]["dx"] = 0
            self.cell_states[k]["dy"] = 0
        self.redraw_matrix()

    def get_cell_at_pos(self, x, y):
        canvas_x = self.canvas.canvasx(x)
        canvas_y = self.canvas.canvasy(y)

        header_x, header_y = 140, 35
        cell_size = 140
        col = int((canvas_x - header_x) // (cell_size + 4))
        row = int((canvas_y - header_y) // (cell_size + 4))
        if 0 <= row < len(self.trts) and 0 <= col < len(self.times):
            return (self.trts[row], self.times[col])
        return None

    def on_click_canvas(self, e):
        cell = self.get_cell_at_pos(e.x, e.y)
        if cell and cell in self.grid_data:
            self.active_cell = cell
            self.drag_start = (e.x, e.y)

    def on_drag_canvas(self, e):
        if self.active_cell and self.drag_start:
            dx = e.x - self.drag_start[0]
            dy = e.y - self.drag_start[1]
            self.cell_states[self.active_cell]["dx"] += dx
            self.cell_states[self.active_cell]["dy"] += dy
            self.drag_start = (e.x, e.y)
            self.redraw_matrix()

    def on_double_click_cell(self, e):
        cell = self.get_cell_at_pos(e.x, e.y)
        if not cell or cell not in self.grid_data:
            return

        win_bc = tk.Toplevel(self)
        win_bc.title(f"Edit Cell: {cell[0]} | {cell[1]}")
        win_bc.geometry("380x260" if self.mode == "manual" else "320x170")
        win_bc.transient(self)

        f = ttk.Frame(win_bc, padding=12)
        f.pack(fill=tk.BOTH, expand=True)

        if self.mode == "manual" and cell in self.candidates:
            cands = self.candidates[cell]
            cand_names = [f"{c['Image']} (PC1: {c['PC1']:.2f})" if c['PC1'] is not None else c['Image'] for c in cands]
            curr_img = self.audit_records.get(cell, {}).get("Image", "")
            curr_idx = 0
            for idx, c in enumerate(cands):
                if c["Image"] == curr_img:
                    curr_idx = idx
                    break

            ttk.Label(f, text="Select Spheroid Image:", font=("Arial", 9, "bold")).pack(anchor="w")
            cb_cand = ttk.Combobox(f, values=cand_names, state="readonly")
            cb_cand.current(curr_idx)
            cb_cand.pack(fill=tk.X, pady=(2, 10))

            def on_spheroid_selected(evt):
                sel_idx = cb_cand.current()
                if sel_idx >= 0:
                    chosen = cands[sel_idx]
                    base_n = Path(chosen["Image"]).stem
                    det_p = Path(chosen["Folder"]) / f"{base_n}_detail.png"
                    q_p = Path(chosen["Folder"]) / f"{base_n}_quantified.png"
                    
                    im_gray = None
                    orig_area_px = None
                    target_meta = q_p if q_p.exists() else (det_p if det_p.exists() else None)
                    if target_meta:
                        try:
                            with Image.open(target_meta) as im_meta:
                                desc = im_meta.info.get("Description", "")
                                if "Base Area:" in desc:
                                    orig_area_px = float(desc.split("Base Area:")[1].split("px")[0].strip())
                        except Exception:
                            pass

                    if det_p.exists():
                        f_det = cv2_imread_unicode(str(det_p), flags=cv2.IMREAD_GRAYSCALE)
                        if f_det is not None:
                            h_f, w_f = f_det.shape[:2]
                            panel = f_det[:, :w_f // 3]
                            top_cut = int(h_f * 0.14)
                            im_gray = panel[top_cut:, :]
                    elif q_p.exists():
                        im_gray = cv2_imread_unicode(str(q_p), flags=cv2.IMREAD_GRAYSCALE)

                    if im_gray is not None:
                        if orig_area_px is None or orig_area_px <= 0:
                            try:
                                _, th = cv2.threshold(im_gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
                                cnts, _ = cv2.findContours(th, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                                if cnts:
                                    orig_area_px = float(max(cv2.contourArea(c) for c in cnts))
                            except Exception:
                                orig_area_px = None
                        self.grid_data[cell] = im_gray
                        self.audit_records[cell] = {
                            "Image": chosen["Image"],
                            "Spreadsheet": chosen["Spreadsheet"],
                            "PC1": chosen["PC1"],
                            "Folder": chosen["Folder"],
                            "Area_DF": chosen.get("Area_DF", 0.0),
                            "Area_Px": orig_area_px
                        }
                        self.redraw_matrix()

            cb_cand.bind("<<ComboboxSelected>>", on_spheroid_selected)

        bri_var = tk.DoubleVar(value=self.cell_states[cell]["bri"])
        con_var = tk.DoubleVar(value=self.cell_states[cell]["con"])

        def update_vals(*args):
            self.cell_states[cell]["bri"] = bri_var.get()
            self.cell_states[cell]["con"] = con_var.get()
            self.redraw_matrix()

        ttk.Label(f, text="Brightness:").pack(anchor="w")
        ttk.Scale(f, from_=-80, to=80, variable=bri_var, command=update_vals).pack(fill=tk.X)
        ttk.Label(f, text="Contrast:").pack(anchor="w", pady=(8, 0))
        ttk.Scale(f, from_=0.2, to=2.5, variable=con_var, command=update_vals).pack(fill=tk.X)

        ttk.Button(f, text="Done", command=win_bc.destroy).pack(pady=(12, 0))

    def redraw_matrix(self):
        self.canvas.delete("all")
        header_x, header_y = 140, 35
        cell_size = 140
        z = self.zoom_factor.get()

        for c_idx, t_val in enumerate(self.times):
            cx = header_x + c_idx * (cell_size + 4) + cell_size // 2
            self.canvas.create_text(cx, 18, text=str(t_val), fill="white", font=("Helvetica", 10, "bold"))

        for r_idx, trt in enumerate(self.trts):
            cy = header_y + r_idx * (cell_size + 4) + cell_size // 2
            self.canvas.create_text(header_x - 10, cy, text=str(trt), fill="white", anchor="e", font=("Helvetica", 9, "bold"))
            bar_x = header_x - 6
            bar_w = 4
            py_start = header_y + r_idx * (cell_size + 4)
            tag_name = f"color_bar_{r_idx}"
            self.canvas.create_rectangle(bar_x - bar_w, py_start, bar_x, py_start + cell_size, fill=self.trt_colors.get(trt, "#FF1493"), outline="", tags=(tag_name,))
            self.canvas.tag_bind(tag_name, "<Button-1>", lambda e, t=trt: self.choose_trt_color(t))

            for c_idx, t_val in enumerate(self.times):
                key = (trt, t_val)
                px = header_x + c_idx * (cell_size + 4)
                py = header_y + r_idx * (cell_size + 4)

                if key in self.grid_data:
                    im_gray = self.grid_data[key]
                    h, w = im_gray.shape[:2]
                    state = self.cell_states[key]
                    im_adj = cv2.convertScaleAbs(im_gray, alpha=state["con"], beta=state["bri"])
                    base_side = min(h, w)
                    crop_side = max(1, int(round(base_side * z)))
                    cx_im = (w // 2) - int(state["dx"] * (crop_side / cell_size))
                    cy_im = (h // 2) - int(state["dy"] * (crop_side / cell_size))
                    padded = cv2.copyMakeBorder(im_adj, crop_side, crop_side, crop_side, crop_side, cv2.BORDER_REPLICATE)
                    p_cx, p_cy = cx_im + crop_side, cy_im + crop_side
                    x1 = max(0, p_cx - crop_side // 2)
                    y1 = max(0, p_cy - crop_side // 2)
                    cropped = padded[y1 : y1 + crop_side, x1 : x1 + crop_side]
                    resized = cv2.resize(cropped, (cell_size, cell_size), interpolation=cv2.INTER_LINEAR)

                    if r_idx == len(self.trts) - 1 and c_idx == len(self.times) - 1:
                        record = self.audit_records.get(key, {})
                        area_df = record.get("Area_DF", 0.0)
                        area_px = record.get("Area_Px", 0.0)
                        is_calibrated_mm = (0.0 < area_df < 100.0) and (area_px is not None and area_px > 0)
                        
                        if is_calibrated_mm:
                            orig_mm_per_px = np.sqrt(area_df / area_px)
                            effective_mm_per_px = orig_mm_per_px * (float(crop_side) / float(cell_size))
                            candidate_sizes = [0.05, 0.1, 0.2, 0.25, 0.5, 1.0, 2.0]
                            real_bar_mm = min(candidate_sizes, key=lambda s: abs(s - (cell_size * 0.22 * effective_mm_per_px)))
                            bar_px = int(round(real_bar_mm / effective_mm_per_px))
                        else:
                            effective_px_ratio = float(crop_side) / float(cell_size)
                            candidate_sizes = [50, 100, 200, 500, 1000]
                            real_bar_px = min(candidate_sizes, key=lambda s: abs(s - (cell_size * 0.22 * effective_px_ratio)))
                            bar_px = int(round(real_bar_px / effective_px_ratio))

                        cv2.rectangle(resized, (cell_size - bar_px - 14, cell_size - 22), (cell_size - 6, cell_size - 6), 255, -1)
                        cv2.line(resized, (cell_size - bar_px - 10, cell_size - 12), (cell_size - 10, cell_size - 12), 0, 2)

                    tk_img = ImageTk.PhotoImage(Image.fromarray(resized), master=self)
                    setattr(self, f"img_{r_idx}_{c_idx}", tk_img)
                    self.canvas.create_image(px, py, anchor="nw", image=tk_img)
                    self.canvas.create_rectangle(px, py, px + cell_size, py + cell_size, outline="#555")

        total_w = header_x + len(self.times) * (cell_size + 4) + 40
        total_h = header_y + len(self.trts) * (cell_size + 4) + 40
        self.canvas.configure(scrollregion=(0, 0, total_w, total_h))

    def choose_trt_color(self, trt):
        chosen = colorchooser.askcolor(color=self.trt_colors.get(trt, "#FF1493"), title=f"Select Color for {trt}")[1]
        if chosen:
            self.trt_colors[trt] = chosen
            self.redraw_matrix()

    def export_matrix_png(self):
        if not self.trts or not self.times:
            messagebox.showwarning("Warning", "No valid data to export matrix.")
            return
        default_tag = "Median" if self.mode == "median" else "Manual"
        custom_name = simpledialog.askstring("Save Matrix", "Enter a name for this custom matrix file:",
            initialvalue=f"Morphological_Kinetics_Matrix_{default_tag}",
            parent=self)
        if not custom_name:
            return

        clean_file_name = "".join(c for c in custom_name.strip() if c.isalnum() or c in ('_', '-', ' ')).replace(' ', '_')
        if not clean_file_name:
            clean_file_name = f"Morphological_Kinetics_Matrix_{default_tag}"
        base_out = Path(self.app.var_bio_out_dir.get()) if self.app.var_bio_out_dir.get() else Path(".")
        target_dir = base_out / "Kinetics_Image_Matrix"
        target_dir.mkdir(parents=True, exist_ok=True)

        target_cell = 400
        z = self.zoom_factor.get()
        rows_panels = []
        label_width = 300
        color_bar_w = 16
        mini_sep_w = 8
        spacing = 10
        v_gap = np.full((target_cell, spacing, 3), 255, dtype=np.uint8)

        for r_idx, trt in enumerate(self.trts):
            cols_panels = []
            for c_idx, t_val in enumerate(self.times):
                key = (trt, t_val)
                if key in self.grid_data:
                    im_gray = self.grid_data[key]
                    h, w = im_gray.shape[:2]
                    state = self.cell_states[key]

                    im_adj = cv2.convertScaleAbs(im_gray, alpha=state["con"], beta=state["bri"])
                    base_side = min(h, w)
                    crop_side = max(1, int(round(base_side * z)))
                    cx_im = (w // 2) - int(state["dx"] * (crop_side / 140))
                    cy_im = (h // 2) - int(state["dy"] * (crop_side / 140))

                    padded = cv2.copyMakeBorder(im_adj, crop_side, crop_side, crop_side, crop_side, cv2.BORDER_REPLICATE)
                    p_cx, p_cy = cx_im + crop_side, cy_im + crop_side
                    cropped = padded[p_cy - crop_side // 2 : p_cy + crop_side // 2, p_cx - crop_side // 2 : p_cx + crop_side // 2]
                    panel = np.full((target_cell, target_cell), 255, dtype=np.uint8)
                    ch, cw = cropped.shape[:2]
                    if ch > target_cell or cw > target_cell:
                        fit_scale = min(target_cell / cw, target_cell / ch)
                        new_w = max(1, int(round(cw * fit_scale)))
                        new_h = max(1, int(round(ch * fit_scale)))
                        patch = cv2.resize(cropped, (new_w, new_h), interpolation=cv2.INTER_LANCZOS4)
                        display_span = float(new_w)
                    else:
                        patch = cropped
                        new_h, new_w = ch, cw
                        display_span = float(crop_side)

                    y_off = (target_cell - new_h) // 2
                    x_off = (target_cell - new_w) // 2
                    panel[y_off : y_off + new_h, x_off : x_off + new_w] = patch
                    resized_3c = cv2.cvtColor(panel, cv2.COLOR_GRAY2BGR)

                    if r_idx == len(self.trts) - 1 and c_idx == len(self.times) - 1:
                        font_sb = cv2.FONT_HERSHEY_SIMPLEX
                        record = self.audit_records.get(key, {})
                        area_df = record.get("Area_DF", 0.0)
                        area_px = record.get("Area_Px", 0.0)
                        is_calibrated_mm = (0.0 < area_df < 100.0) and (area_px is not None and area_px > 0)
                        if is_calibrated_mm:
                            orig_mm_per_px = np.sqrt(area_df / area_px)
                            effective_mm_per_px = orig_mm_per_px * (float(crop_side) / display_span)
                            ideal_bar_px = target_cell * 0.22
                            ideal_mm = ideal_bar_px * effective_mm_per_px
                            candidate_sizes = [0.05, 0.1, 0.2, 0.25, 0.5, 1.0, 2.0]
                            real_bar_mm = min(candidate_sizes, key=lambda s: abs(s - ideal_mm))
                            bar_px = int(round(real_bar_mm / effective_mm_per_px))
                            if real_bar_mm < 1.0:
                                sb_text = f"{int(round(real_bar_mm * 1000))} µm"
                            else:
                                sb_text = f"{real_bar_mm:g} mm"
                        else:
                            effective_px_ratio = float(crop_side) / display_span
                            ideal_orig_px = (target_cell * 0.22) * effective_px_ratio
                            candidate_sizes = [50, 100, 200, 500, 1000]
                            real_bar_px = min(candidate_sizes, key=lambda s: abs(s - ideal_orig_px))
                            bar_px = int(round(real_bar_px / effective_px_ratio))
                            sb_text = f"{real_bar_px} px"

                        (tw, th), _ = cv2.getTextSize(sb_text, font_sb, 0.45, 1)
                        bx2 = target_cell - 20
                        bx1 = bx2 - bar_px
                        by = target_cell - 20
                        cv2.rectangle(resized_3c, (bx1 - 8, by - th - 8), (bx2 + 8, by + 8), (255, 255, 255), -1)
                        cv2.line(resized_3c, (bx1, by), (bx2, by), (0, 0, 0), 3)
                        tx = bx1 + (bar_px - tw) // 2
                        cv2.putText(resized_3c, sb_text, (tx, by - 6), font_sb, 0.42, (0, 0, 0), 1, cv2.LINE_AA)

                    cols_panels.append(resized_3c)
                else:
                    cols_panels.append(np.full((target_cell, target_cell, 3), 255, dtype=np.uint8))
                if c_idx < len(self.times) - 1:
                    cols_panels.append(v_gap)

            row_mat = cv2.hconcat(cols_panels)

            hex_col = self.trt_colors.get(trt, "#FF1493").lstrip("#")
            r_c, g_c, b_c = tuple(int(hex_col[i:i+2], 16) for i in (0, 2, 4))
            bgr_color = (b_c, g_c, r_c)
            color_bar_w = 16 
            color_bar = np.full((target_cell, color_bar_w, 3), bgr_color, dtype=np.uint8)
            sep_mini = np.full((target_cell, 8, 3), 255, dtype=np.uint8)
            row_with_bar = cv2.hconcat([color_bar, sep_mini, row_mat])

            lbl_panel = np.full((target_cell, label_width, 3), 255, dtype=np.uint8)
            font_scale = 0.65
            (lw, lh), _ = cv2.getTextSize(str(trt), cv2.FONT_HERSHEY_DUPLEX, font_scale, 1)
            while lw > (label_width - 25) and font_scale > 0.4:
                font_scale -= 0.05
                (lw, lh), _ = cv2.getTextSize(str(trt), cv2.FONT_HERSHEY_DUPLEX, font_scale, 1)
            text_x = label_width - lw - 15
            text_y = (target_cell + lh) // 2
            cv2.putText(lbl_panel, str(trt), (text_x, text_y), cv2.FONT_HERSHEY_DUPLEX, font_scale, (0, 0, 0), 1, cv2.LINE_AA)
            rows_panels.append(cv2.hconcat([lbl_panel, row_with_bar]))

        final_grid = cv2.vconcat(rows_panels)

        header_top = np.full((60, final_grid.shape[1], 3), 255, dtype=np.uint8)
        font_hdr = cv2.FONT_HERSHEY_DUPLEX
        offset_x = label_width + color_bar_w + mini_sep_w

        for c_idx, t_val in enumerate(self.times):
            lbl_t = str(t_val)
            (tw, th), _ = cv2.getTextSize(lbl_t, font_hdr, 0.8, 2)
            cell_center_x = int(offset_x + (c_idx * (target_cell + spacing)) + (target_cell // 2))
            tx = cell_center_x - (tw // 2)
            cv2.putText(header_top, lbl_t, (tx, 42), font_hdr, 0.8, (0, 0, 0), 2, cv2.LINE_AA)

        full_matrix = cv2.vconcat([header_top, final_grid])
        file_tag = "Median" if self.mode == "median" else "Manual"
        save_path = target_dir / f"{clean_file_name}.png"
        cv2_imwrite_unicode(str(save_path), full_matrix)
        inject_png_metadata(str(save_path), f"Kinetics Image Matrix ({clean_file_name}).")

        txt_path = target_dir / f"{clean_file_name}_Mapping_Log.txt"
        with open(txt_path, "w", encoding="utf-8") as f:
            f.write("=" * 80 + "\n")
            f.write(f"CARCINOMETER - KINETICS IMAGE MATRIX AUDIT LOG ({file_tag.upper()} MODE)\n")
            f.write("=" * 80 + "\n\n")
            for trt in self.trts:
                f.write(f"TREATMENT: {trt}\n" + "-" * 40 + "\n")
                for t_val in self.times:
                    key = (trt, t_val)
                    if key in self.audit_records:
                        info = self.audit_records[key]
                        pc1_s = f"{info['PC1']:.4f}" if info['PC1'] is not None else "N/A"
                        f.write(f"  • Time: {str(t_val):<8} | Image: {info['Image']} | Spreadsheet: {info['Spreadsheet']} | PC1: {pc1_s}\n")
                    else:
                        f.write(f"  • Time: {str(t_val):<8} | [No image available]\n")
                f.write("\n")

        messagebox.showinfo("Success", f"Matrix and audit log saved to:\n{save_path.name}\n{txt_path.name}")


# =============================================================================
# 9. MAIN APPLICATION CLASS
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
        self.orig_stdout = sys.stdout
        self.orig_stderr = sys.stderr
        self.logger_handler = None
        self.root.protocol("WM_DELETE_WINDOW", self.on_close_app)

        try:
            icon_path = get_resource_path("icon.ico")
            if os.path.exists(icon_path):
                self.root.iconbitmap(icon_path)
        except Exception as e:
            print(f"Note: Could not load application window icon: {e}")
        
        self.var_factor = tk.StringVar(master=self.root, value="0.0")
        self.var_folder = tk.StringVar(master=self.root)
        self.var_filter = tk.StringVar(master=self.root, value="Bilateral")
        self._last_valid_filter = "Bilateral"
        self.ai_model = None
        self.ai_onnx_path = ""
        self.ai_json_path = ""
        self.var_ai_status = tk.StringVar(master=self.root, value="No model loaded")
        self.var_ext = tk.StringVar(master=self.root)
        self.var_csv = tk.StringVar(master=self.root, value="USA")
        self.var_mode = tk.StringVar(master=self.root, value="Brightfield")
        self.var_color = tk.StringVar(master=self.root, value="Color")
        self.analysis_mode = tk.StringVar(master=self.root, value="Isolated Spheroid (One per image)")
        self.var_exp_name = tk.StringVar(master=self.root, value="")
        self.var_scale_active = tk.BooleanVar(master=self.root, value=True)
        self.var_scale_len = tk.StringVar(master=self.root, value="1.0")
        self.var_clean_img = tk.BooleanVar(master=self.root, value=True)
        self.var_mask_img = tk.BooleanVar(master=self.root, value=False)
        self.bio_exp_view_mode = tk.StringVar(master=self.root, value="All Experiments (Combined)")
        self.bio_exp_filter_var = tk.StringVar(master=self.root, value="All")

        self.img_list = []
        self.filtered_img_list = []
        self.current_manual_path = None
        self.current_manual_data = None
        self.processed_img_display = None
        self.log_handle = None
        self.lbl_bio_status = None
        self.btn_run_pipeline = None
        self.bio_active_files = []
        self.abort_requested = False
        self.is_running = False
        self.btn_start = None
        self.btn_back_auto = None
        self.var_bio_out_dir = tk.StringVar(master=self.root, value="")
        self.bio_cleaned_df = None
        self.bio_pca_df = None
        self.bio_loadings_df = None
        self.bio_selected_control = None
        self.bio_chosen_features = []
        self.editor_target_type = None
        self.editor_fig = None
        self.editor_canvas = None
        self.editor_title_var = tk.StringVar(master=self.root)
        self.editor_xlabel_var = tk.StringVar(master=self.root)
        self.editor_ylabel_var = tk.StringVar(master=self.root)
        self.editor_xlim_min = tk.StringVar(master=self.root)
        self.editor_xlim_max = tk.StringVar(master=self.root)
        self.editor_ylim_min = tk.StringVar(master=self.root)
        self.editor_ylim_max = tk.StringVar(master=self.root)
        self.editor_font_size = tk.StringVar(master=self.root, value="11")
        self.editor_show_pc_pct = tk.BooleanVar(master=self.root, value=False)
        
        self.f_bio_setup = None
        self.f_bio_dash = None
        self.f_editor = None
        self.bio_setup_built = False
        self.bio_dash_built = False
        self.bio_image_folders = {}
        self.bio_trt_colors = {}
        self.bio_trt_order = []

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
        left_panel = ttk.Frame(self.root, width=380)
        left_panel.pack(side=tk.LEFT, fill=tk.Y)
        left_panel.pack_propagate(False)

        menu_canvas = tk.Canvas(left_panel, highlightthickness=0)
        menu_scrollbar = ttk.Scrollbar(
            left_panel,
            orient=tk.VERTICAL,
            command=menu_canvas.yview,
        )
        menu_canvas.configure(yscrollcommand=menu_scrollbar.set)
        menu_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        menu_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        left = ttk.Frame(menu_canvas, padding=10)
        left_window = menu_canvas.create_window((0, 0), window=left, anchor="nw")
        left.bind(
            "<Configure>",
            lambda event: menu_canvas.configure(
                scrollregion=menu_canvas.bbox("all")
            ),
        )
        menu_canvas.bind(
            "<Configure>",
            lambda event: menu_canvas.itemconfigure(left_window, width=event.width),
        )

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
            values=["Isolated Spheroid (One per image)", "Spheroid Scanning (Multiple per image)","Statistical Bioanalysis (PCA & Kinetics)"],
            state="readonly",
            width=22
        )
        self.mode_combo.pack(side=tk.RIGHT, fill=tk.X, expand=True)
        self.mode_combo.bind("<<ComboboxSelected>>", self.update_ui_for_mode)

        self.btn_load_folder = ttk.Button(left, text="Load Folder...", command=self.load_folder, style="Accent.TButton")
        self.btn_load_folder.pack(fill=tk.X, pady=5)

        self.analysis_set_frame = ttk.LabelFrame(left, text="Settings", padding=10)
        f_csv = ttk.Frame(self.analysis_set_frame)
        f_csv.pack(fill=tk.X, pady=3)
        ttk.Label(f_csv, text="CSV Format:").pack(side=tk.LEFT)
        ttk.Combobox(f_csv, textvariable=self.var_csv, values=["USA", "BRA"], width=8, state="readonly").pack(side=tk.RIGHT)
        f_exp = ttk.Frame(self.analysis_set_frame)
        f_exp.pack(fill=tk.X, pady=3)
        ttk.Label(f_exp, text="Experiment Name:").pack(side=tk.LEFT)
        self.entry_exp = ttk.Entry(f_exp, textvariable=self.var_exp_name, width=12)
        self.entry_exp.pack(side=tk.RIGHT)


        self.set_frame = ttk.LabelFrame(left, text="Settings", padding=10)
        self.set_frame.pack(fill=tk.X, pady=10)

        fr = ttk.Frame(self.set_frame); fr.pack(fill=tk.X, pady=2)
        ttk.Label(fr, text="Conversion Factor:").pack(side=tk.LEFT)
        self.entry_factor = ttk.Entry(fr, textvariable=self.var_factor, width=15)
        self.entry_factor.pack(side=tk.RIGHT)
        ttk.Button(self.set_frame, text="Generate Factor...", command=self.open_calibrator).pack(fill=tk.X, pady=2)

        self.filter_frame = ttk.LabelFrame(self.set_frame, text="Segmentation / Filter", padding=6)
        self.filter_frame.pack(fill=tk.X, pady=(6, 4))
        f_filt_row = ttk.Frame(self.filter_frame)
        f_filt_row.pack(fill=tk.X)
        ttk.Label(f_filt_row, text="Method:").pack(side=tk.LEFT)
        self.combo_filter = ttk.Combobox(
            f_filt_row,
            textvariable=self.var_filter,
            values=["Bilateral", "Gaussian", "AI Model"],
            width=16,
            state="readonly",
        )
        self.combo_filter.pack(side=tk.RIGHT)
        self.combo_filter.bind("<<ComboboxSelected>>", self.on_filter_selected)
        self.ai_subframe = ttk.Frame(self.filter_frame)
        ttk.Label(
            self.ai_subframe,
            textvariable=self.var_ai_status,
            font=("Arial", 8, "italic"),
            foreground="#005580",
            wraplength=310,
        ).pack(anchor="w", pady=(4, 2))
        ttk.Button(
            self.ai_subframe,
            text="Change Model...",
            command=lambda: self.open_ai_model_dialog(revert_on_cancel=False),
        ).pack(fill=tk.X)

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

        self.mask_frame = ttk.Frame(self.set_frame); self.mask_frame.pack(fill=tk.X, pady=(0, 5))
        self.chk_mask = ttk.Checkbutton(self.mask_frame, text="Generate Mask Images", variable=self.var_mask_img)
        self.chk_mask.pack(side=tk.LEFT)

        log_frame = ttk.LabelFrame(left, text="Event Log", padding=5)
        log_frame.pack(side=tk.BOTTOM, fill=tk.BOTH, expand=True, pady=5)
        self.txt_log = tk.Text(log_frame, height=10, width=30, state=tk.DISABLED, font=("Courier New", 8))
        scr = ttk.Scrollbar(log_frame, command=self.txt_log.yview)
        self.txt_log.config(yscrollcommand=scr.set); self.txt_log.pack(side=tk.LEFT, fill=tk.BOTH, expand=True); scr.pack(side=tk.RIGHT, fill=tk.Y)

        self.right_panel = ttk.Frame(self.root, padding=20)
        self.right_panel.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)
        
        self.f_menu = ttk.Frame(self.right_panel)
        self.f_auto = ttk.Frame(self.right_panel)
        self.f_manual = ttk.Frame(self.right_panel)
        self.f_bio_setup = ttk.Frame(self.right_panel)
        self.f_bio_dash = ttk.Frame(self.right_panel)
        self.f_editor = ttk.Frame(self.right_panel)
        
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

    def on_filter_selected(self, event=None):
        selected = self.var_filter.get()
        if selected == "AI Model":
            if not ai.ONNX_AVAILABLE:
                messagebox.showerror(
                    "ONNX Runtime Missing",
                    "AI segmentation requires 'onnxruntime'.\n"
                    f"Details: {ai.ONNX_IMPORT_ERROR}\n\nReverting to {self._last_valid_filter}.",
                    parent=self.root,
                )
                self.var_filter.set(self._last_valid_filter)
                return

            if self.ai_model is None:
                self.open_ai_model_dialog(revert_on_cancel=True)
            else:
                self._last_valid_filter = "AI Model"
                self.ai_subframe.pack(fill=tk.X, pady=(2, 0))
        else:
            self._last_valid_filter = selected
            self.ai_subframe.pack_forget()

    def open_ai_model_dialog(self, revert_on_cancel=False):
        win = tk.Toplevel(self.root)
        win.title("Load Segmentation Model")
        win.geometry("540x210")
        win.resizable(False, False)
        win.transient(self.root)
        win.grab_set()

        main_fr = ttk.Frame(win, padding=14)
        main_fr.pack(fill=tk.BOTH, expand=True)

        ttk.Label(
            main_fr,
            text="Select a ONNX model (.onnx) and its config file (.json):",
            font=("Arial", 10, "bold"),
        ).pack(anchor="w")
        ttk.Label(
            main_fr,
            text="Tip: If both files are in the same folder, selecting either one fills the pair automatically.",
            font=("Arial", 8, "italic"),
            foreground="gray",
        ).pack(anchor="w", pady=(2, 10))

        var_onnx = tk.StringVar(value=self.ai_onnx_path)
        var_json = tk.StringVar(value=self.ai_json_path)

        def browse_file(kind):
            if kind == "onnx":
                ft = [("ONNX Model", "*.onnx"), ("All Files", "*.*")]
                title = "Select ONNX Model File"
            else:
                ft = [("Model Config JSON", "*.json"), ("All Files", "*.*")]
                title = "Select Model JSON Config File"

            chosen = filedialog.askopenfilename(title=title, filetypes=ft, parent=win)
            if not chosen:
                return

            paired_onnx, paired_json = ai.resolve_model_pair(chosen)
            if kind == "onnx":
                var_onnx.set(chosen)
                if paired_json:
                    var_json.set(str(paired_json))
            else:
                var_json.set(chosen)
                if paired_onnx:
                    var_onnx.set(str(paired_onnx))

        # ONNX
        r1 = ttk.Frame(main_fr); r1.pack(fill=tk.X, pady=4)
        ttk.Label(r1, text="ONNX File:", width=11).pack(side=tk.LEFT)
        ttk.Entry(r1, textvariable=var_onnx).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)
        ttk.Button(r1, text="Browse...", command=lambda: browse_file("onnx")).pack(side=tk.RIGHT)

        # JSON
        r2 = ttk.Frame(main_fr); r2.pack(fill=tk.X, pady=4)
        ttk.Label(r2, text="JSON Config:", width=11).pack(side=tk.LEFT)
        ttk.Entry(r2, textvariable=var_json).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)
        ttk.Button(r2, text="Browse...", command=lambda: browse_file("json")).pack(side=tk.RIGHT)

        def cancel_dialog():
            win.destroy()
            if revert_on_cancel and self.ai_model is None:
                self.var_filter.set(self._last_valid_filter)
                self.ai_subframe.pack_forget()

        def confirm_load():
            onnx_p = var_onnx.get().strip()
            json_p = var_json.get().strip()
            if not onnx_p or not json_p:
                messagebox.showwarning(
                    "Missing Files",
                    "Please select both the .onnx model file and its .json configuration file.",
                    parent=win,
                )
                return

            try:
                model = ai.ONNXSegmentationModel(onnx_p, json_p)
            except Exception as err:
                messagebox.showerror(
                    "Model Load Error",
                    f"Could not initialize the selected model:\n\n{err}",
                    parent=win,
                )
                return

            self.ai_model = model
            self.ai_onnx_path = onnx_p
            self.ai_json_path = json_p
            self.var_ai_status.set(model.get_summary())
            self.var_filter.set("AI Model")
            self._last_valid_filter = "AI Model"
            self.ai_subframe.pack(fill=tk.X, pady=(2, 0))
            print(f"Loaded segmentation model: {model.get_summary()}")
            win.destroy()

        btn_fr = ttk.Frame(main_fr); btn_fr.pack(fill=tk.X, side=tk.BOTTOM, pady=(14, 0))
        ttk.Button(btn_fr, text="Cancel", command=cancel_dialog).pack(side=tk.LEFT)
        ttk.Button(btn_fr, text="Load Model", style="Accent.TButton", command=confirm_load).pack(side=tk.RIGHT)

        win.protocol("WM_DELETE_WINDOW", cancel_dialog)
    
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
            self.btn_load_folder.pack(fill=tk.X, pady=5)
            self.set_frame.pack(fill=tk.X, pady=10)
            self.sb_frame.pack(fill=tk.X, pady=5)
            self.clean_frame.pack(fill=tk.X, pady=(0, 5))
            self.mask_frame.pack_forget()
            self.mask_frame.pack(fill=tk.X, pady=(0, 5))
            self.analysis_set_frame.pack_forget()
            
        elif selected_mode == "Spheroid Scanning (Multiple per image)":
            self.btn_load_folder.pack(fill=tk.X, pady=5)
            self.set_frame.pack(fill=tk.X, pady=10)
            self.sb_frame.pack_forget()
            self.clean_frame.pack_forget()
            self.analysis_set_frame.pack_forget()

        elif selected_mode == "Statistical Bioanalysis (PCA & Kinetics)":
            self.set_frame.pack_forget()
            self.show_bioanalysis_setup()
            self.btn_load_folder.pack_forget()
            self.analysis_set_frame.pack(fill=tk.X, pady=10)

    def redirect_logging(self):
        self.logger_handler = QueueLogger(self.txt_log, self.log_handle)
        sys.stdout = self.logger_handler
        sys.stderr = self.logger_handler


    def show_menu(self): 
        if self.f_auto: self.f_auto.pack_forget()
        if self.f_manual: self.f_manual.pack_forget()
        if self.f_bio_setup: self.f_bio_setup.pack_forget()
        if self.f_bio_dash: self.f_bio_dash.pack_forget()
        if self.f_editor: self.f_editor.pack_forget()
        if self.f_menu: self.f_menu.place(relx=0.5, rely=0.5, anchor=tk.CENTER)

    def exit_bioanalysis_to_main(self):
        if messagebox.askyesno("Exit Bioanalysis", "Return to the main menu and reset current bioanalysis session?"):
            self.bio_cleaned_df = None
            self.bio_pca_df = None
            self.bio_loadings_df = None
            self.bio_active_files = []
            self.bio_image_folders = {}
            self.var_bio_out_dir.set("")
            self.analysis_mode.set("Isolated Spheroid (One per image)")
            self.update_ui_for_mode()

    def show_bioanalysis_setup(self):
        self.f_auto.pack_forget()
        self.f_manual.pack_forget()
        self.f_bio_dash.pack_forget()
        self.f_editor.pack_forget()
        self.f_menu.place_forget()
        self.f_bio_setup.pack(fill=tk.BOTH, expand=True)

        if not self.bio_setup_built:
            top_bar_setup = ttk.Frame(self.f_bio_setup)
            top_bar_setup.pack(fill=tk.X, padx=10, pady=5)
            ttk.Button(top_bar_setup, text="← Main Menu", command=self.exit_bioanalysis_to_main).pack(side=tk.LEFT)
            center_frame = ttk.Frame(self.f_bio_setup)
            center_frame.place(relx=0.5, rely=0.5, anchor=tk.CENTER)

            ttk.Label(
                center_frame, 
                text="Statistical Bioanalysis & Kinetics", 
                font=("Arial", 16, "bold"),
                foreground="#005580"
            ).pack(pady=(0, 20))

            ttk.Button(
                center_frame, 
                text="Load Spreadsheets...", 
                width=32, 
                command=self.load_bio_spreadsheets
            ).pack(pady=8)

            self.lbl_bio_status = ttk.Label(
                center_frame, 
                text="No spreadsheets loaded.", 
                font=("Arial", 10, "italic"),
                foreground="gray"
            )
            self.lbl_bio_status.pack(pady=10)

            self.btn_run_pipeline = ttk.Button(
                center_frame, 
                text="Configure Metadata & Continue →", 
                width=32, 
                style="Accent.TButton", 
                state=tk.DISABLED,
                command=self.open_metadata_mapping_window
            )
            self.btn_run_pipeline.pack(pady=8)
            self.bio_setup_built = True

    def show_bioanalysis_dashboard(self):
        if self.f_auto: self.f_auto.pack_forget()
        if self.f_manual: self.f_manual.pack_forget()
        if self.f_bio_setup: self.f_bio_setup.pack_forget()
        if self.f_editor: self.f_editor.pack_forget()
        if self.f_menu: self.f_menu.place_forget()
        self.f_bio_dash.pack(fill=tk.BOTH, expand=True)

        if not self.bio_dash_built:
            top_header = ttk.Frame(self.f_bio_dash, padding=5)
            top_header.pack(fill=tk.X, pady=(0, 10))

            ttk.Button(top_header, text="← Main Menu", command=self.exit_bioanalysis_to_main).pack(side=tk.LEFT, padx=5)

            ttk.Label(
                top_header,
                text="Statistical Bioanalysis & Kinetics",
                font=("Arial", 16, "bold"),
                foreground="#005580",
            ).pack(anchor=tk.CENTER)

            self.lbl_exp_header = ttk.Label(
                top_header,
                text="EXPERIMENT: [None]",
                font=("Arial", 10, "bold"),
                foreground="#555555",
            )
            self.lbl_exp_header.pack(anchor=tk.CENTER, pady=2)

            def update_header_name(*args):
                    name = self.var_exp_name.get().strip()
                    self.lbl_exp_header.config(text=f"EXPERIMENT: {name.upper() if name else '[NONE]'}")
            self.var_exp_name.trace_add("write", update_header_name)
            update_header_name()

            panes_container = ttk.Frame(self.f_bio_dash)
            panes_container.pack(fill=tk.BOTH, expand=True)

            # --- LEFT COLUMN: PCA ANALYSIS & CUSTOMIZE ---
            col_left = ttk.Frame(panes_container, padding=5)
            col_left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
            self.box_pca = ttk.LabelFrame(col_left, text="PCA Analysis", padding=10)
            self.box_pca.pack(fill=tk.X, pady=5)

            fr_out = ttk.Frame(self.box_pca)
            fr_out.pack(fill=tk.X, pady=5)
            ttk.Label(fr_out, text="Output:").pack(side=tk.LEFT, padx=5)
            self.entry_out_dir = ttk.Entry(fr_out, textvariable=self.var_bio_out_dir, state="readonly", cursor="hand2")
            self.entry_out_dir.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)
            self.entry_out_dir.bind("<Button-1>", lambda e: self.choose_bio_output_dir())

            fr_pca_btns = ttk.Frame(self.box_pca)
            fr_pca_btns.pack(pady=10)
            self.btn_pca_back = ttk.Button(fr_pca_btns, text="Back", width=12, command=self.show_bioanalysis_setup)
            self.btn_pca_back.pack(side=tk.LEFT, padx=5)
            self.btn_pca_run = ttk.Button(
                fr_pca_btns, 
                text="Run", 
                width=12, 
                style="Accent.TButton", 
                state=tk.NORMAL if self.var_bio_out_dir.get() else tk.DISABLED, 
                command=self.execute_bio_pipeline
            )
            self.btn_pca_run.pack(side=tk.LEFT, padx=5)

            self.box_custom = ttk.LabelFrame(col_left, text="Customize", padding=10)
            self.box_custom.pack(fill=tk.BOTH, expand=True, pady=10)
            self.btn_cust_traj = ttk.Button(self.box_custom, text="PCA Trajectory Map", style="Accent.TButton", state=tk.DISABLED, command=lambda: self.open_plot_editor("trajectory"))
            self.btn_cust_traj.pack(fill=tk.X, padx=15, pady=4)
            self.btn_cust_ellipses = ttk.Button(self.box_custom, text="PCA Confidence Ellipses", style="Accent.TButton", state=tk.DISABLED, command=lambda: self.open_plot_editor("ellipses"))
            self.btn_cust_ellipses.pack(fill=tk.X, padx=15, pady=4)
            self.btn_cust_heatmap = ttk.Button(self.box_custom, text="Hierarchical Heatmap", style="Accent.TButton", state=tk.DISABLED, command=lambda: self.open_plot_editor("heatmap"))
            self.btn_cust_heatmap.pack(fill=tk.X, padx=15, pady=4)
            self.btn_cust_load = ttk.Button(self.box_custom, text="PCA Loadings Plot", style="Accent.TButton", state=tk.DISABLED, command=lambda: self.open_plot_editor("loadings"))
            self.btn_cust_load.pack(fill=tk.X, padx=15, pady=4)

            # --- ROGHT COLUMN: IMAGE KINETICS ---
            col_right = ttk.Frame(panes_container)
            col_right.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True, padx=(5, 0))

            box_folders = ttk.LabelFrame(col_right, text="Image Folders Mapping", padding=10)
            box_folders.pack(fill=tk.X, pady=(0, 10))

            self.btn_load_img_folders = ttk.Button(box_folders, text="Load Image Output Folders...", command=self.open_image_folder_mapper, state=tk.DISABLED)
            self.btn_load_img_folders.pack(fill=tk.X, pady=4)

            self.lbl_folders_status = ttk.Label(box_folders, text="No image folders mapped.", foreground="gray", font=("Arial", 8, "italic"))
            self.lbl_folders_status.pack(anchor="w", pady=(2, 0))

            # Representative by Median PC1
            box_median = ttk.LabelFrame(col_right, text="Representative (Median PC1)", padding=10)
            box_median.pack(fill=tk.X, pady=6)
            ttk.Label(box_median, text="Automated selection based on central morphological score.", font=("Arial", 8), foreground="gray").pack(anchor="w", pady=(0, 4))
            self.btn_open_matrix_median = ttk.Button(box_median, text="Open Interactive Matrix Builder →", state=tk.DISABLED, command=self.open_matrix_editor_median)
            self.btn_open_matrix_median.pack(fill=tk.X)

            # Free Choice (Manual Selection)
            box_manual = ttk.LabelFrame(col_right, text="Free Choice (Manual Selection)", padding=10)
            box_manual.pack(fill=tk.X, pady=6)
            ttk.Label(box_manual, text="Choose individual spheroids per condition via dropdowns.", font=("Arial", 8), foreground="gray").pack(anchor="w", pady=(0, 4))
            self.btn_open_matrix_manual = ttk.Button(box_manual, text="Open Interactive Matrix Builder →", state=tk.DISABLED, command=self.open_matrix_editor_manual)
            self.btn_open_matrix_manual.pack(fill=tk.X)

            self.bio_dash_built = True

    def choose_bio_output_dir(self):
        if not hasattr(self, "bio_cleaned_df") or self.bio_cleaned_df is None:
            messagebox.showwarning("Setup Required", "Please configure spreadsheets and metadata first.")
            return

        chosen_dir = filedialog.askdirectory(title="Select Output Directory for Analysis Results", parent=self.root)
        if chosen_dir:
            self.var_bio_out_dir.set(chosen_dir)
            out_path = Path(chosen_dir)
            consolidated_path = out_path / "PCA_Ready_Dataset.csv"
            save_secured_dataframe(self.bio_cleaned_df, consolidated_path, csv_format=self.var_csv.get())
            print(f"\n[SUCCESS] PCA Ready Dataset saved successfully to:\n{consolidated_path}\n")
            messagebox.showinfo("Dataset Generated", f"PCA Ready Dataset saved successfully to:\n{chosen_dir}")
            self.btn_pca_run.config(state=tk.NORMAL)

    def execute_bio_pipeline(self):
        out_dir = self.var_bio_out_dir.get().strip()
        if not out_dir:
            messagebox.showerror("Error", "Please select an output directory first.")
            return

        raw_name = self.var_exp_name.get().strip()
        exp_name = "".join(c for c in raw_name if c.isalnum() or c in ('_', '-')).strip()
        if not exp_name:
            exp_name = "Spheroid_Analysis"

        csv_fmt = self.var_csv.get()
        features = list(self.bio_chosen_features) if self.bio_chosen_features else None
        ctrl_group = self.bio_selected_control
        cleaned_df_snapshot = self.bio_cleaned_df.copy() if self.bio_cleaned_df is not None else None

        if cleaned_df_snapshot is None or cleaned_df_snapshot.empty:
            messagebox.showerror("Error", "No valid dataset available for PCA.")
            return

        loading_win = tk.Toplevel(self.root)
        loading_win.title("Processing Bioanalysis")
        loading_win.geometry("420x130")
        loading_win.resizable(False, False)
        loading_win.transient(self.root)
        loading_win.grab_set()
        loading_win.protocol("WM_DELETE_WINDOW", lambda: None)
        f_load = ttk.Frame(loading_win, padding=20)
        f_load.pack(fill=tk.BOTH, expand=True)
        ttk.Label(
            f_load,
            text="Running statistical PCA and rendering figures...\nPlease wait.",
            font=("Arial", 10, "bold"),
            justify=tk.CENTER
        ).pack(pady=(0, 10))
        prog_bar = ttk.Progressbar(f_load, mode='indeterminate', length=320)
        prog_bar.pack(pady=5)
        prog_bar.start(10)

        self.btn_pca_back.config(state=tk.DISABLED)
        self.btn_pca_run.config(state=tk.DISABLED)

        def close_loading_modal():
            try:
                prog_bar.stop()
            except Exception:
                pass
            try:
                if loading_win.winfo_exists():
                    loading_win.grab_release()
                    loading_win.destroy()
            except Exception:
                pass
            try:
                self.root.update_idletasks()
            except Exception:
                pass

        def on_success(final_df, loadings_df):
            close_loading_modal()
            self.bio_loadings_df = loadings_df
            self.bio_pca_df = final_df

            self.btn_cust_traj.config(state=tk.NORMAL)
            self.btn_cust_ellipses.config(state=tk.NORMAL)
            self.btn_cust_heatmap.config(state=tk.NORMAL)
            self.btn_cust_load.config(state=tk.NORMAL)
            self.btn_load_img_folders.config(state=tk.NORMAL)
            self.btn_pca_back.config(state=tk.NORMAL)
            self.btn_pca_run.config(state=tk.NORMAL)

            print("[SUCCESS] All analysis outputs and authenticated plots generated successfully.\n")
            messagebox.showinfo("Success", "Analysis completed successfully!\n\nOpening output folder...")

            try:
                if sys.platform == "win32":
                    os.startfile(out_dir)
                elif sys.platform == "darwin":
                    import subprocess
                    subprocess.Popen(["open", out_dir])
                else:
                    import subprocess
                    subprocess.Popen(["xdg-open", out_dir])
            except Exception as open_err:
                print(f"Note: Could not open output folder automatically: {open_err}")

        def on_error(err):
            close_loading_modal()
            messagebox.showerror("Pipeline Error", f"An error occurred during analysis:\n{err}")
            print(f"*** Bioanalysis Error: {err} ***")
            self.btn_pca_back.config(state=tk.NORMAL)
            self.btn_pca_run.config(state=tk.NORMAL)

        def worker():
            try:
                print("-" * 40 + "\n")
                print("RUNNING BIOANALYSIS PIPELINE...")
                print("[STEP 1/2] Computing PCA scores and loadings...")
                pca_df, _, _, loadings_df = compute_spheroid_pca(
                    cleaned_df_snapshot,
                    features=features
                )
                print("[STEP 2/2] Generating plots and saving analysis report...")
                final_df = run_full_spheroid_pipeline(
                    pca_df,
                    loadings_df=loadings_df,
                    control_group=ctrl_group,
                    save_plots=True,
                    output_dir=out_dir,
                    exp_name=exp_name,
                    csv_format=csv_fmt
                )
                print("[STEP 2/2] Pipeline finished. Returning to UI...")
                self.root.after(0, lambda: on_success(final_df, loadings_df))
            except Exception as e:
                self.root.after(0, lambda err=e: on_error(err))

        threading.Thread(target=worker, daemon=True).start()

    def load_bio_spreadsheets(self):
        file_paths = filedialog.askopenfilenames(
            title="Select CarcinoMeter Spreadsheets for Bioanalysis",
            filetypes=[("CarcinoMeter CSV", "*.csv"), ("All CSV Files", "*.csv")],
        )

        if not file_paths and not hasattr(self, "bio_selected_files"):
            return

        if not hasattr(self, "bio_selected_files"):
            self.bio_selected_files = []

        for f in file_paths:
            resolved_path = str(Path(f).resolve())
            if resolved_path not in self.bio_selected_files:
                self.bio_selected_files.append(resolved_path)

        sel_win = tk.Toplevel(self.root)
        sel_win.title("Audit & Select Spreadsheets")
        sel_win.geometry("620x450")
        sel_win.transient(self.root)
        sel_win.grab_set()

        ttk.Label(
            sel_win,
            text="Verify and select spreadsheets to include in the analysis:",
            font=("Arial", 10, "bold"),
        ).pack(anchor="w", padx=15, pady=(15, 5))

        frame_list = ttk.Frame(sel_win)
        frame_list.pack(fill=tk.BOTH, expand=True, padx=15, pady=5)

        canvas = tk.Canvas(frame_list)
        scrollbar = ttk.Scrollbar(frame_list, orient="vertical", command=canvas.yview)
        scrollable_frame = ttk.Frame(canvas)
        scrollable_frame.bind("<Configure>",lambda e: canvas.configure(scrollregion=canvas.bbox("all")),)
        canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        file_vars = {}

        def render_file_list():
            for child in scrollable_frame.winfo_children():
                child.destroy()

            for f_path in self.bio_selected_files:
                p_obj = Path(f_path)
                p_name = p_obj.name
                msg = audit_secured_csv_file(f_path)
                is_valid = "SUCCESS" in msg
                label_text = (f"✓ {p_name} (Authentic)" if is_valid else f"⚠ {p_name} ({msg})")

                var = file_vars.get(f_path, tk.BooleanVar(value=is_valid))
                if not is_valid:
                    var.set(False)
                file_vars[f_path] = var
                state_mode = "normal" if is_valid else "disabled"
                chk = ttk.Checkbutton(scrollable_frame, text=label_text, variable=var, state=state_mode)
                chk.pack(anchor="w", pady=3)

        render_file_list()
        btn_frame = ttk.Frame(sel_win)
        btn_frame.pack(fill=tk.X, padx=15, pady=10)

        def toggle_all(select_state):
            for f_path, v in file_vars.items():
                msg = audit_secured_csv_file(f_path)
                if "SUCCESS" in msg:
                    v.set(select_state)
                else:
                    v.set(False)

        def add_more_files():
            more_paths = filedialog.askopenfilenames(title="Add More CarcinoMeter Spreadsheets",filetypes=[("CarcinoMeter CSV", "*.csv"), ("All CSV Files", "*.csv")])
            for f in more_paths:
                resolved_path = str(Path(f).resolve())
                if resolved_path not in self.bio_selected_files:
                    self.bio_selected_files.append(resolved_path)
            render_file_list()

        ttk.Button(btn_frame, text="Select All", command=lambda: toggle_all(True)).pack(side=tk.LEFT, padx=3)
        ttk.Button(btn_frame, text="Deselect All", command=lambda: toggle_all(False)).pack(side=tk.LEFT, padx=3)
        ttk.Button(btn_frame, text="+ Add Spreadsheets...", command=add_more_files).pack(side=tk.LEFT, padx=10)

        def confirm_selection():
            active_files = [f for f, v in file_vars.items() if v.get()]
            if not active_files:
                messagebox.showwarning(
                    "Selection Empty",
                    "Please select at least one spreadsheet to proceed.",
                    parent=sel_win,
                )
                return

            self.bio_active_files = active_files
            sel_win.destroy()
            if self.lbl_bio_status:
                self.lbl_bio_status.config(text=f"Loaded {len(self.bio_active_files)} authenticated CSV file(s).", foreground="#008000")
            if self.btn_run_pipeline:
                self.btn_run_pipeline.config(state=tk.NORMAL)
            self.open_metadata_mapping_window()

        ttk.Button(btn_frame, text="Continue →", style="Accent.TButton", command=confirm_selection).pack(side=tk.RIGHT, padx=3)

    def open_metadata_mapping_window(self):
      """
        Launches the experimental metadata assignment dialogue, allowing batch mapping of treatments 
        and timepoints to quantified image datasets before PCA modeling.
      """
      
      if not hasattr(self, "bio_active_files") or not self.bio_active_files:
        return

      map_win = tk.Toplevel(self.root)
      map_win.title("Assign Experimental Metadata (Treatment & Time)")
      map_win.geometry("980x550")
      map_win.transient(self.root)
      map_win.grab_set()
      top_frame = ttk.Frame(map_win, padding=10)
      top_frame.pack(fill=tk.X)

      ttk.Label(top_frame, text=("Select images from the list (use Click, Shift, Ctrl, or Drag) and assign Treatment & Time:"), font=("Arial", 10, "bold"),).pack(anchor="w")

      table_frame = ttk.Frame(map_win)
      table_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)
      tree = ttk.Treeview(table_frame, columns=("Spreadsheet", "Image", "ObjectID", "Experiment", "Treatment", "Time"), show="headings", selectmode="extended")
      tree.tag_configure("even_block", background="#ffffff")
      tree.tag_configure("odd_block", background="#A1A1A1")

      tree.heading("Spreadsheet", text="Spreadsheet File")
      tree.heading("Image", text="Image Name")
      tree.heading("ObjectID", text="Object ID")
      tree.heading("Experiment", text="Experiment")
      tree.heading("Treatment", text="Treatment")
      tree.heading("Time", text="Time")

      tree.column("Spreadsheet", width=220)
      tree.column("Image", width=200)
      tree.column("ObjectID", width=80, anchor="center")
      tree.column("Experiment", width=120)
      tree.column("Treatment", width=180)
      tree.column("Time", width=120)

      tree_scroll = ttk.Scrollbar(table_frame, orient="vertical", command=tree.yview)
      tree.configure(yscrollcommand=tree_scroll.set)
      tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
      tree_scroll.pack(side=tk.RIGHT, fill=tk.Y)

      existing_treatments = set()
      existing_times = set()
      existing_experiments = set()
      row_counter = 0
    
      for f_path in self.bio_active_files:
        p_obj = Path(f_path).resolve()
        try:
            sep = ";"
            dec = ","
            df_temp = pd.read_csv(
                p_obj,
                comment="#",
                sep=sep,
                decimal=dec,
                encoding="utf-8-sig",
                dtype={"Object_ID": str})
            if "Image" not in df_temp.columns:
                alt_sep = "," if sep == ";" else ";"
                alt_dec = "." if sep == "," else ","
                df_temp = pd.read_csv(
                p_obj,
                comment="#",
                sep=alt_sep,
                decimal=alt_dec,
                encoding="utf-8-sig",
                dtype={"Object_ID": str})

            sheet_name = p_obj.name
            for idx, row in df_temp.iterrows():
                if "Spreadsheet" in row and pd.notna(row["Spreadsheet"]) and str(row["Spreadsheet"]).strip():
                    sheet_name = str(row["Spreadsheet"]).strip()
                else:
                    sheet_name = p_obj.name
                img_name = str(row["Image"])
                obj_id = str(row["Object_ID"]) if "Object_ID" in row else "01"
                trt_val = str(row["Treatment"]).strip() if "Treatment" in row and pd.notna(row["Treatment"]) else ""
                time_val = str(row["Time"]).strip() if "Time" in row and pd.notna(row["Time"]) else ""
                if trt_val and trt_val.lower() not in ["none", "nan", "null"]:
                    existing_treatments.add(trt_val)
                if time_val and time_val.lower() not in ["none", "nan", "null"]:
                    existing_times.add(time_val)
                exp_val = (
                    str(row["Experiment"]).strip()
                    if "Experiment" in row and pd.notna(row["Experiment"])
                    else "")
                if exp_val and exp_val.lower() not in ["none", "nan", "null"]:
                    existing_experiments.add(exp_val)
                block_index = row_counter // 5
                tag_name = "even_block" if block_index % 2 == 0 else "odd_block"
                tree.insert("", "end", values=(sheet_name, img_name, obj_id, exp_val, trt_val, time_val), tags=(tag_name,))
                row_counter += 1

        except Exception as e:
            print(f"Error loading {p_obj.name}: {e}")

      edit_frame = ttk.LabelFrame(map_win, text="Batch Assign Metadata to Selected Rows", padding=10)
      edit_frame.pack(fill=tk.X, padx=10, pady=10)

      ttk.Label(edit_frame, text="Experiment:").grid(row=0, column=0, padx=5, sticky="w")
      combo_experiment = ttk.Combobox(edit_frame, values=sorted(list(existing_experiments)), width=12)
      combo_experiment.grid(row=0, column=1, padx=5)

      ttk.Label(edit_frame, text="Treatment:").grid(row=0, column=2, padx=5, sticky="w")
      combo_treatment = ttk.Combobox(edit_frame, values=sorted(list(existing_treatments)), width=14)
      combo_treatment.grid(row=0, column=3, padx=5)

      ttk.Label(edit_frame, text="Time:").grid(row=0, column=4, padx=5, sticky="w")
      combo_time = ttk.Combobox(edit_frame, values=sorted(list(existing_times)), width=10)
      combo_time.grid(row=0, column=5, padx=5)

      def apply_to_selected():
        selected_items = tree.selection()
        if not selected_items:
            messagebox.showwarning("No Selection","Please select one or more rows from the table first.", parent=map_win)
            return

        new_trt = combo_treatment.get().strip()
        new_time = combo_time.get().strip()
        new_exp = combo_experiment.get().strip()

        if new_trt:
            existing_treatments.add(new_trt)
            combo_treatment["values"] = sorted(list(existing_treatments))

        if new_time:
            existing_times.add(new_time)
            combo_time["values"] = sorted(list(existing_times))

        if new_exp:
            existing_experiments.add(new_exp)
            combo_experiment["values"] = sorted(list(existing_experiments))

        for item in selected_items:
            vals = list(tree.item(item, "values"))
            if new_exp:
                vals[3] = new_exp
            if new_trt:
                vals[4] = new_trt
            vals[5] = new_time
            tree.item(item, values=vals)

      def clear_selected():
        selected_items = tree.selection()
        if not selected_items:
            messagebox.showwarning("No Selection", "Please select one or more rows to clear.", parent=map_win)
            return
        for item in selected_items:
            vals = list(tree.item(item, "values"))
            vals[3] = ""
            vals[4] = ""
            vals[5] = ""
            tree.item(item, values=vals)

      ttk.Button(edit_frame, text="Apply to Selected Rows", style="Accent.TButton", command=apply_to_selected).grid(row=0, column=6, padx=5)
      ttk.Button(edit_frame, text="Clear Selected", command=clear_selected).grid(row=0, column=7, padx=5)
      bottom_fr = ttk.Frame(map_win, padding=10)
      bottom_fr.pack(fill=tk.X)

      def select_all_tree():
        tree.selection_set(tree.get_children())
      ttk.Button(bottom_fr, text="Select All Images", command=select_all_tree).pack(side=tk.LEFT)

      def save_and_close():
        grouped_data = {}
        unassigned_images = []
        all_items = tree.get_children()

        for item in all_items:
            try:
              vals = tree.item(item, "values")
              sheet_name = str(vals[0])
              img_name = str(vals[1])
              obj_id = str(vals[2])
              exp_val = str(vals[3]).strip() if len(vals) > 3 else ""
              trt = str(vals[4]).strip() if len(vals) > 4 else ""
              time_val = str(vals[5]).strip() if len(vals) > 5 else ""

              if not trt or trt.lower() in ["none", "nan", "null"]:
                unassigned_images.append((img_name, sheet_name, obj_id))
                continue

              if time_val and exp_val:
                key = f"{trt}_{time_val}_{exp_val}"
              elif time_val:
                key = f"{trt}_{time_val}"
              elif exp_val:
                key = f"{trt}_{exp_val}"
              else:
                key = trt

              if key not in grouped_data:
                grouped_data[key] = {
                    "Treatment": trt,
                    "Time": time_val,
                    "Experiment": exp_val,
                    "identifiers": [],
                }
              grouped_data[key]["identifiers"].append(
                  (img_name, sheet_name, obj_id)
              )

            except Exception as err:
              print(f"Error reading row {item}: {err}")

        if unassigned_images:
            print("\n=== UNASSIGNED IMAGES DETECTED ===")
            print(f"Total images without Treatment assignment: {len(unassigned_images)}")
            for un_img in unassigned_images:
                print(f" - {un_img}")
            print("[NOTICE] Unassigned images will be excluded from statistical models.\n")
            confirm_discard = messagebox.askyesno("Unassigned Images Warning",f"There are {len(unassigned_images)} image(s) without a assigned treatment."
                                                    "\n\nUnassigned images will be excluded from statistical models.\nDo you wish to proceed anyway?",
                                                    parent=map_win,)
            if not confirm_discard:
                return

        self.mapping_dict = grouped_data
        map_win.destroy()
        master_df = load_and_group_carcinometer_sheets(self.bio_active_files)
        self.bio_cleaned_df = apply_group_mapping(master_df, self.mapping_dict)

        candidate_cols = ["Area", "Circularity", "Roughness", "Aspect_Ratio"]
        for c in candidate_cols:
            if c in self.bio_cleaned_df.columns:
                self.bio_cleaned_df[c] = pd.to_numeric(
                    self.bio_cleaned_df[c].astype(str).str.replace(",", ".", regex=False),
                    errors="coerce"
                )

        common_features = [
            c for c in candidate_cols 
            if c in self.bio_cleaned_df.columns and self.bio_cleaned_df[c].notna().any()
        ]
        self.bio_chosen_features = self.select_pca_features(common_features)
        if not self.bio_chosen_features:
            return
        unique_treatments = sorted([t for t in self.bio_cleaned_df["Treatment"].unique() if t])
        self.bio_trt_order = list(unique_treatments)
        if unique_treatments:
            palette_defaults = sns.color_palette("deep", n_colors=len(unique_treatments)).as_hex()
            self.bio_trt_colors = dict(zip(unique_treatments, palette_defaults))
        else:
            self.bio_trt_colors = {}
        self.bio_selected_control = self.select_control_group(unique_treatments)
        self.show_bioanalysis_dashboard()
      ttk.Button(bottom_fr, text="Save Metadata & Ready", style="Accent.TButton", command=save_and_close).pack(side=tk.RIGHT)

    def pick_bio_trt_color(self, trt, btn_widget):
        from tkinter import colorchooser
        curr = self.bio_trt_colors.get(trt, "#1f77b4")
        chosen = colorchooser.askcolor(color=curr, title=f"Select Color for {trt}")[1]
        if chosen:
            self.bio_trt_colors[trt] = chosen
            btn_widget.config(background=chosen)
            self.redraw_editor_plot()

    def select_pca_features(self, available_features):
        selected_features = []
        win = tk.Toplevel(self.root)
        win.title("Select Features for PCA")
        win.transient(self.root)
        win.grab_set()

        ttk.Label(
            win,
            text="Select morphometric features for PCA:",
            font=("Arial", 9, "bold")
        ).pack(anchor="w", padx=25, pady=(12, 6))

        vars_dict = {}
        for feat in available_features:
            is_required = (feat == "Circularity")
            var = tk.BooleanVar(value=True)
            vars_dict[feat] = var
            ttk.Checkbutton(
                win,
                text=f"{feat} (Required)" if is_required else feat,
                variable=var,
                state="disabled" if is_required else "normal"
            ).pack(anchor="w", padx=40, pady=8)

        def on_confirm():
            chosen = [f for f, v in vars_dict.items() if v.get() or f == "Circularity"]
            if len(chosen) < 2:
                messagebox.showwarning("Selection Error", "Please select at least 2 features for PCA.", parent=win)
                return
            selected_features.extend(chosen)
            win.destroy()

        ttk.Button(win, text="Confirm Selection", style="Accent.TButton", command=on_confirm).pack(pady=12)
        self.root.wait_window(win)
        return selected_features

    def select_control_group(self, available_treatments):
        selected_control = {"value": None}
        win = tk.Toplevel(self.root)
        win.title("Select Baseline Control")
        win.geometry("380x180")
        win.resizable(False, False)
        win.transient(self.root)
        win.grab_set()

        ttk.Label(
            win, 
            text="Select reference control group (Optional):\n(Used to set Baseline T0 = 0.0 in kinetics)", 
            font=("Arial", 9)
        ).pack(padx=20, pady=(15, 10))

        options = ["None (Global PC1)"] + list(available_treatments)
        var_ctrl = tk.StringVar(value="None (Global PC1)")
        combo_ctrl = ttk.Combobox(win, textvariable=var_ctrl, values=options, state="readonly", width=25)
        combo_ctrl.pack(pady=5)

        def on_confirm():
            val = var_ctrl.get()
            selected_control["value"] = None if val == "None (Global PC1)" else val
            win.destroy()

        ttk.Button(win, text="Confirm & Run", style="Accent.TButton", command=on_confirm).pack(pady=15)
        self.root.wait_window(win)
        return selected_control["value"]

    def update_editor_save_button_state(self):
        if not hasattr(self, 'btn_editor_save') or self.editor_target_type != "heatmap":
            return
        ftype = self.heatmap_filter_type.get() if hasattr(self, 'heatmap_filter_type') else "All Data"
        if ftype in ["By Specific Treatment", "By Specific Time"]:
            self.btn_editor_save.config(text="Save as... (Custom PNG)")
        else:
            self.btn_editor_save.config(text="Save & Overwrite PNG")

    def open_bio_reorder_window(self):
        df_src = self.bio_pca_df if self.bio_pca_df is not None else self.bio_cleaned_df
        if df_src is None: return

        if not self.bio_trt_order:
            self.bio_trt_order = sorted([t for t in df_src["Treatment"].dropna().unique().tolist() if str(t)])

        win_reorder = tk.Toplevel(self.root)
        win_reorder.title("Reorder Treatments")
        win_reorder.geometry("320x350")
        win_reorder.transient(self.root)
        win_reorder.grab_set()

        ttk.Label(win_reorder, text="Arrange Treatment Legend/Plot Order:", font=("Arial", 9, "bold")).pack(padx=10, pady=(10, 5), anchor="w")

        frame_lb = ttk.Frame(win_reorder)
        frame_lb.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

        lb = tk.Listbox(frame_lb, selectmode=tk.SINGLE, font=("Arial", 10))
        lb.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        for t in self.bio_trt_order:
            lb.insert(tk.END, t)
        lb.select_set(0)

        btn_box = ttk.Frame(frame_lb)
        btn_box.pack(side=tk.RIGHT, fill=tk.Y, padx=(5, 0))

        def move_up():
            idx = lb.curselection()
            if not idx or idx[0] == 0: return
            i = idx[0]
            val = lb.get(i)
            lb.delete(i)
            lb.insert(i - 1, val)
            lb.select_set(i - 1)

        def move_down():
            idx = lb.curselection()
            if not idx or idx[0] == lb.size() - 1: return
            i = idx[0]
            val = lb.get(i)
            lb.delete(i)
            lb.insert(i + 1, val)
            lb.select_set(i + 1)

        ttk.Button(btn_box, text="▲ Up", width=8, command=move_up).pack(pady=5)
        ttk.Button(btn_box, text="▼ Down", width=8, command=move_down).pack(pady=5)

        def confirm():
            self.bio_trt_order = list(lb.get(0, tk.END))
            win_reorder.destroy()
            self.redraw_editor_plot()

        ttk.Button(win_reorder, text="Apply Order", style="Accent.TButton", command=confirm).pack(pady=10)

    def open_plot_editor(self, plot_type):
        if self.bio_pca_df is None:
            messagebox.showwarning("Notice", "Please run the bioanalysis pipeline first.")
            return

        self.editor_target_type = plot_type
        self.f_bio_dash.pack_forget()
        self.f_editor.pack(fill=tk.BOTH, expand=True)

        for widget in self.f_editor.winfo_children():
            widget.destroy()

        top_bar = ttk.Frame(self.f_editor)
        top_bar.pack(fill=tk.X, pady=(0, 10))
        lbl_map = {
            "loadings": "Customize: PCA Loadings Plot",
            "trajectory": "Customize: PCA Trajectory Map",
            "ellipses": "Customize: PCA Confidence Ellipses",
            "heatmap": "Customize: Hierarchical Heatmap"
        }
        ttk.Label(top_bar, text=lbl_map.get(plot_type, "Plot Editor"), font=("Arial", 13, "bold"), foreground="#005580").pack(side=tk.LEFT)
        ttk.Button(top_bar, text="← Back to Bioanalysis", command=self.exit_plot_editor).pack(side=tk.RIGHT, padx=5)

        body_frame = ttk.Frame(self.f_editor)
        body_frame.pack(fill=tk.BOTH, expand=True)
        ctrl_frame = ttk.LabelFrame(body_frame, text="Parameters", padding=10, width=260)
        ctrl_frame.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 10))
        ctrl_frame.pack_propagate(False)

        ttk.Label(ctrl_frame, text="Chart Title:").pack(anchor="w", pady=(2, 0))
        ttk.Entry(ctrl_frame, textvariable=self.editor_title_var).pack(fill=tk.X, pady=(0, 6))
        ttk.Label(ctrl_frame, text="X-Axis Label:").pack(anchor="w", pady=(2, 0))
        ttk.Entry(ctrl_frame, textvariable=self.editor_xlabel_var).pack(fill=tk.X, pady=(0, 6))
        ttk.Label(ctrl_frame, text="Y-Axis Label:").pack(anchor="w", pady=(2, 0))
        ttk.Entry(ctrl_frame, textvariable=self.editor_ylabel_var).pack(fill=tk.X, pady=(0, 6))

        if plot_type in ["trajectory", "ellipses"]:
            f_colors = ttk.LabelFrame(ctrl_frame, text="Treatment Colors", padding=6)
            f_colors.pack(fill=tk.X, pady=6)
            ttk.Button(f_colors, text="Reorder Legend Order...", command=self.open_bio_reorder_window).pack(fill=tk.X, pady=(0, 6))

            df_src = self.bio_pca_df if self.bio_pca_df is not None else self.bio_cleaned_df
            if df_src is not None:
                if not self.bio_trt_order:
                    self.bio_trt_order = sorted([t for t in df_src["Treatment"].dropna().unique().tolist() if str(t)])

                for trt in self.bio_trt_order:
                    fr_row = ttk.Frame(f_colors)
                    fr_row.pack(fill=tk.X, pady=2)
                    ttk.Label(fr_row, text=f"{trt}:", font=("Arial", 8)).pack(side=tk.LEFT)
                    cur_col = self.bio_trt_colors.get(trt, "#1f77b4")
                    btn_col = tk.Button(fr_row, bg=cur_col, width=4, relief="ridge", cursor="hand2")
                    btn_col.pack(side=tk.RIGHT)
                    btn_col.config(command=lambda t=trt, b=btn_col: self.pick_bio_trt_color(t, b))

        f_exp = ttk.LabelFrame(ctrl_frame, text="Experiment View", padding=6)
        f_exp.pack(fill=tk.X, pady=5)

        df_src = (
            self.bio_pca_df
            if self.bio_pca_df is not None
            else self.bio_cleaned_df
        )
        exp_options = ["All"]
        if df_src is not None and "Experiment" in df_src.columns:
            exp_vals = sorted([
                str(e)
                for e in df_src["Experiment"].dropna().unique()
                if str(e).strip() and str(e).lower() not in ["none", "nan"]
            ])
            exp_options.extend(exp_vals)

        if self.bio_exp_filter_var.get() not in exp_options:
            self.bio_exp_filter_var.set("All")

        ttk.Label(f_exp, text="Filter Experiment:", font=("Arial", 8)).pack(
            anchor="w"
        )
        cb_exp_filter = ttk.Combobox(
            f_exp,
            textvariable=self.bio_exp_filter_var,
            values=exp_options,
            state="readonly",
        )
        cb_exp_filter.pack(fill=tk.X, pady=(0, 4))
        cb_exp_filter.bind(
            "<<ComboboxSelected>>", lambda e: self.redraw_editor_plot()
        )

        if plot_type == "trajectory":
            ttk.Label(f_exp, text="Trajectory Mode:", font=("Arial", 8)).pack(
                anchor="w"
            )
            cb_exp_mode = ttk.Combobox(
                f_exp,
                textvariable=self.bio_exp_view_mode,
                values=[
                    "All Experiments (Combined)",
                    "Separate Trajectories by Experiment",
                ],
                state="readonly",
            )
            cb_exp_mode.pack(fill=tk.X)
            cb_exp_mode.bind(
                "<<ComboboxSelected>>", lambda e: self.redraw_editor_plot()
            )    

        if plot_type == "loadings":
            ttk.Checkbutton(
                ctrl_frame,
                text="Show PC1 & PC2 Explained Variance",
                variable=self.editor_show_pc_pct,
                command=self.redraw_editor_plot
            ).pack(anchor="w", pady=(6, 2))

        if plot_type == "heatmap":
            f_filter = ttk.LabelFrame(ctrl_frame, text="Data Scope / Subset", padding=6)
            f_filter.pack(fill=tk.X, pady=5)

            self.heatmap_filter_type = tk.StringVar(value="All Data")
            self.heatmap_filter_val = tk.StringVar(value="All")

            cb_ftype = ttk.Combobox(
                f_filter,
                textvariable=self.heatmap_filter_type,
                values=["All Data", "By Specific Treatment", "By Specific Time"],
                state="readonly"
            )
            cb_ftype.pack(fill=tk.X, pady=(0, 4))

            self.cb_fval = ttk.Combobox(f_filter, textvariable=self.heatmap_filter_val, state="disabled")
            self.cb_fval.pack(fill=tk.X)

            f_order = ttk.LabelFrame(ctrl_frame, text="Conditions Sorting", padding=6)
            f_order.pack(fill=tk.X, pady=5)

            self.heatmap_order_var = tk.StringVar(value="Treatment → Time")
            self.cb_order = ttk.Combobox(
                f_order,
                textvariable=self.heatmap_order_var,
                values=["Treatment → Time", "Time → Treatment", "Hierarchical (Full Clustering)"],
                state="readonly"
            )
            self.cb_order.pack(fill=tk.X)

            def on_filter_type_changed(e):
                ftype = self.heatmap_filter_type.get()
                df_src = self.bio_pca_df if self.bio_pca_df is not None else self.bio_cleaned_df

                if ftype == "By Specific Treatment":
                    vals = sorted([str(t) for t in df_src["Treatment"].dropna().unique() if str(t)])
                    self.cb_fval.config(values=vals, state="readonly")
                    if vals: self.heatmap_filter_val.set(vals[0])
                    self.cb_order.config(values=["Time (Chronological)", "Hierarchical (Full Clustering)"])
                    self.heatmap_order_var.set("Time (Chronological)")
                elif ftype == "By Specific Time":
                    if "Time_Num" not in df_src.columns and "Time" in df_src.columns:
                        df_src["Time_Num"] = df_src["Time"].astype(str).str.replace(",", ".", regex=False).str.extract(r"(\d+(?:\.\d+)?)")[0].astype(float).fillna(0)
                    vals = [str(t) for t in df_src.sort_values("Time_Num")["Time"].dropna().unique()]
                    self.cb_fval.config(values=vals, state="readonly")
                    if vals: self.heatmap_filter_val.set(vals[0])
                    self.cb_order.config(values=["Treatment", "Hierarchical (Full Clustering)"])
                    self.heatmap_order_var.set("Treatment")
                else:
                    self.cb_fval.config(values=[], state="disabled")
                    self.heatmap_filter_val.set("All")
                    self.cb_order.config(values=["Treatment → Time", "Time → Treatment", "Hierarchical (Full Clustering)"])
                    self.heatmap_order_var.set("Treatment → Time")

                self.update_editor_save_button_state()
                self.redraw_editor_plot()

            cb_ftype.bind("<<ComboboxSelected>>", on_filter_type_changed)
            self.cb_fval.bind("<<ComboboxSelected>>", lambda e: (self.update_editor_save_button_state(), self.redraw_editor_plot()))
            self.cb_order.bind("<<ComboboxSelected>>", lambda e: self.redraw_editor_plot())

        if plot_type != "heatmap":
            fr_lims = ttk.Frame(ctrl_frame)
            fr_lims.pack(fill=tk.X, pady=6)
            ttk.Label(fr_lims, text="X-Limits (Min / Max):").grid(row=0, column=0, columnspan=2, sticky="w")
            ttk.Entry(fr_lims, textvariable=self.editor_xlim_min, width=7).grid(row=1, column=0, padx=2, pady=2)
            ttk.Entry(fr_lims, textvariable=self.editor_xlim_max, width=7).grid(row=1, column=1, padx=2, pady=2)

            ttk.Label(fr_lims, text="Y-Limits (Min / Max):").grid(row=2, column=0, columnspan=2, sticky="w", pady=(4, 0))
            ttk.Entry(fr_lims, textvariable=self.editor_ylim_min, width=7).grid(row=3, column=0, padx=2, pady=2)
            ttk.Entry(fr_lims, textvariable=self.editor_ylim_max, width=7).grid(row=3, column=1, padx=2, pady=2)

        fr_f = ttk.Frame(ctrl_frame)
        fr_f.pack(fill=tk.X, pady=6)
        ttk.Label(fr_f, text="Font Size:").pack(side=tk.LEFT)
        ttk.Combobox(fr_f, textvariable=self.editor_font_size, values=["9", "10", "11", "12", "14", "16"], width=6, state="readonly").pack(side=tk.RIGHT)
        ttk.Button(ctrl_frame, text="Update Preview", command=self.redraw_editor_plot).pack(fill=tk.X, pady=(12, 4))
        self.btn_editor_save = ttk.Button(ctrl_frame, text="Save & Overwrite PNG", style="Accent.TButton", command=self.save_editor_plot_overwrite)
        self.btn_editor_save.pack(fill=tk.X, pady=4)
        self.editor_plot_container = ttk.Frame(body_frame, style="White.TFrame")
        self.editor_plot_container.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)
        self.init_editor_defaults()
        self.redraw_editor_plot()

    def exit_plot_editor(self):
        self.f_editor.pack_forget()
        self.show_bioanalysis_dashboard()

    def init_editor_defaults(self):
        df = self.bio_pca_df
        pt = self.editor_target_type
        x_pad = (df["PC1"].max() - df["PC1"].min()) * 0.1
        y_pad = (df["PC2"].max() - df["PC2"].min()) * 0.1
        x_min, x_max = df["PC1"].min() - x_pad, df["PC1"].max() + x_pad
        y_min, y_max = df["PC2"].min() - y_pad, df["PC2"].max() + y_pad

        if pt == "trajectory":
            self.editor_title_var.set("Morphological Trajectory Map")
            self.editor_xlabel_var.set("PC1 Score (Morphological Index)")
            self.editor_ylabel_var.set("PC2 Score")
            self.editor_xlim_min.set(f"{x_min:.2f}"); self.editor_xlim_max.set(f"{x_max:.2f}")
            self.editor_ylim_min.set(f"{y_min:.2f}"); self.editor_ylim_max.set(f"{y_max:.2f}")

        elif pt == "loadings":
            self.editor_title_var.set("PCA Feature Weights (Loadings)")
            self.editor_xlabel_var.set("Contribution / Weight")
            self.editor_ylabel_var.set("Features")
            self.editor_xlim_min.set("-1.0"); self.editor_xlim_max.set("1.0")
            self.editor_ylim_min.set(""); self.editor_ylim_max.set("")

        elif pt == "ellipses":
            self.editor_title_var.set("PCA 95% Confidence Ellipses")
            self.editor_xlabel_var.set("PC1 Score (Morphological Index)")
            self.editor_ylabel_var.set("PC2 Score")
            self.editor_xlim_min.set(f"{x_min:.2f}"); self.editor_xlim_max.set(f"{x_max:.2f}")
            self.editor_ylim_min.set(f"{y_min:.2f}"); self.editor_ylim_max.set(f"{y_max:.2f}")

        elif pt == "heatmap":
            self.editor_title_var.set("Hierarchical Morphological ClusterMap")
            self.editor_xlabel_var.set("Morphometric Features")
            self.editor_ylabel_var.set("Experimental Conditions")
            self.editor_xlim_min.set(""); self.editor_xlim_max.set("")
            self.editor_ylim_min.set(""); self.editor_ylim_max.set("")

    def redraw_editor_plot(self):
        """
        Rerenders the active bioanalysis plot (trajectory, confidence ellipses, clustermap, or loadings) 
        inside the plot editor preview canvas applying custom axis limits, font sizes, colors, and label orders.
        """

        df = self.bio_pca_df
        pt = self.editor_target_type
        if df is None: return
        if "Time_Num" not in df.columns and "Time" in df.columns:
            df["Time_Num"] = (df["Time"].astype(str).str.replace(",", ".", regex=False)
                              .str.extract(r"(\d+(?:\.\d+)?)")[0].astype(float).fillna(0))

        if self.editor_fig is not None:
            plt.close(self.editor_fig)
            self.editor_fig = None
        plt.close('all')

        if self.editor_canvas:
            self.editor_canvas.get_tk_widget().destroy()
            self.editor_canvas = None

        f_size = int(self.editor_font_size.get())
        fig, ax = plt.subplots(figsize=(8.0, 5.5), dpi=100)
        sns.set_theme(style="ticks", palette="deep")

        # Parsing limits
        def get_lim(min_var, max_var):
            try: return float(min_var.get().replace(",", ".")), float(max_var.get().replace(",", "."))
            except: return None
        x_lims = get_lim(self.editor_xlim_min, self.editor_xlim_max)
        y_lims = get_lim(self.editor_ylim_min, self.editor_ylim_max)
        if hasattr(self, "bio_trt_order") and self.bio_trt_order:
            unique_trts = [t for t in self.bio_trt_order if t in df["Treatment"].values]
        else:
            unique_trts = sorted([t for t in df["Treatment"].dropna().unique().tolist() if str(t)])
        if not hasattr(self, "bio_trt_colors") or not self.bio_trt_colors:
            palette_hex = sns.color_palette("deep", n_colors=len(unique_trts)).as_hex()
            self.bio_trt_colors = dict(zip(unique_trts, palette_hex))
        trt_colors = {t: self.bio_trt_colors.get(t, "#1f77b4") for t in unique_trts}
        df_plot = df.copy()
        selected_exp = (
            self.bio_exp_filter_var.get()
            if hasattr(self, "bio_exp_filter_var")
            else "All"
            )
        if (selected_exp and selected_exp != "All" and "Experiment" in df_plot.columns):
            df_plot = df_plot[df_plot["Experiment"].astype(str) == selected_exp]
            if df_plot.empty:
                return

        if pt == "trajectory":
          sns.scatterplot(data=df_plot, x="PC1", y="PC2", hue="Treatment", hue_order=unique_trts, palette=trt_colors, alpha=0.15, s=30, legend=False, ax=ax)
          exp_mode = (
              self.bio_exp_view_mode.get()
              if hasattr(self, "bio_exp_view_mode")
              else "All Experiments (Combined)"
          )
          if (exp_mode == "Separate Trajectories by Experiment" and "Experiment" in df_plot.columns):
            centroids = (
                df_plot.groupby(
                    ["Treatment", "Experiment", "Time", "Time_Num"],
                    as_index=False,
                )[["PC1", "PC2"]]
                .mean()
                .sort_values("Time_Num")
            )
            for trt in unique_trts:
              sub_trt = centroids[centroids["Treatment"] == trt]
              if sub_trt.empty:
                continue
              c = trt_colors[trt]
              for exp_id, group in sub_trt.groupby("Experiment"):
                group = group.sort_values("Time_Num")
                pts = group[["PC1", "PC2", "Time"]].values
                for i in range(len(pts) - 1):
                  ax.annotate(
                      "",
                      xy=(pts[i + 1][0], pts[i + 1][1]),
                      xytext=(pts[i][0], pts[i][1]),
                      arrowprops=dict(
                          arrowstyle="-|>",
                          color=c,
                          lw=1.8,
                          mutation_scale=13,
                          linestyle="--",
                          alpha=0.85,
                      ),
                      zorder=3,
                  )
                for row in pts:
                  ax.scatter(
                      row[0],
                      row[1],
                      color=c,
                      s=240,
                      edgecolor="black",
                      linewidth=1.1,
                      zorder=4,
                  )
                  time_label = (
                      f"{str(row[2]).replace('Day ', 'D').replace('day', 'D').strip()}:{exp_id}"
                  )
                  ax.text(
                      row[0],
                      row[1],
                      time_label,
                      fontsize=6.5,
                      fontweight="bold",
                      color="white",
                      ha="center",
                      va="center",
                      zorder=5,
                  )
          else:
            centroids = (
                df_plot.groupby(
                    ["Treatment", "Time", "Time_Num"], as_index=False
                )[["PC1", "PC2"]]
                .mean()
                .sort_values("Time_Num")
            )
            for trt in unique_trts:
              group = centroids[centroids["Treatment"] == trt]
              if group.empty:
                continue
              c = trt_colors[trt]
              pts = group[["PC1", "PC2", "Time"]].values
              for i in range(len(pts) - 1):
                ax.annotate(
                    "",
                    xy=(pts[i + 1][0], pts[i + 1][1]),
                    xytext=(pts[i][0], pts[i][1]),
                    arrowprops=dict(
                        arrowstyle="-|>",
                        color=c,
                        lw=2.0,
                        mutation_scale=14,
                        alpha=0.85,
                    ),
                    zorder=3,
                )
              for row in pts:
                ax.scatter(
                    row[0],
                    row[1],
                    color=c,
                    s=260,
                    edgecolor="black",
                    linewidth=1.2,
                    zorder=4,
                )
                time_label = (str(row[2]).replace("Day ", "D").replace("day", "D").strip())
                ax.text(
                    row[0],
                    row[1],
                    time_label,
                    fontsize=7.5,
                    fontweight="bold",
                    color="white",
                    ha="center",
                    va="center",
                    zorder=5,
                )

          for trt in unique_trts:
            ax.scatter(
                [],
                [],
                color=trt_colors[trt],
                s=60,
                edgecolor="black",
                linewidth=0.8,
                label=trt,
            )

          ax.axvline(0, color="gray", linestyle="--", linewidth=0.8, alpha=0.7)
          ax.axhline(0, color="gray", linestyle="--", linewidth=0.8, alpha=0.7)
          if x_lims:
            ax.set_xlim(x_lims)
          if y_lims:
            ax.set_ylim(y_lims)
          ax.legend(bbox_to_anchor=(1.02, 1), loc="upper left", fontsize=f_size - 2, title="Treatments")

        elif pt == "ellipses":
            sns.scatterplot(
                data=df_plot, 
                x="PC1", 
                y="PC2", 
                hue="Treatment", 
                hue_order=unique_trts,
                palette=trt_colors, 
                s=45, 
                edgecolor="black", 
                linewidth=0.5, 
                alpha=0.8, 
                ax=ax
            )

            for trt in unique_trts:
                sub = df_plot[df_plot["Treatment"] == trt]
                c = trt_colors[trt]
                draw_confidence_ellipse(sub["PC1"], sub["PC2"], ax, edgecolor=c, linewidth=2.0, alpha=0.9)

            loadings_df = getattr(self, "bio_loadings_df", None)
            if loadings_df is not None:
                scale_pc1 = max(abs(df_plot["PC1"].min()), abs(df_plot["PC1"].max())) * 0.75
                scale_pc2 = max(abs(df_plot["PC2"].min()), abs(df_plot["PC2"].max())) * 0.75
                
                for feat, row in loadings_df.iterrows():
                    col_pc1 = "PC1_Loading" if "PC1_Loading" in row else "PC1"
                    col_pc2 = "PC2_Loading" if "PC2_Loading" in row else "PC2"
                    lx = row[col_pc1] * scale_pc1
                    ly = row[col_pc2] * scale_pc2
                    
                    ax.annotate(
                        "",
                        xy=(lx, ly),
                        xytext=(0, 0),
                        arrowprops=dict(arrowstyle="->", color="#B22222", lw=1.6, mutation_scale=12),
                        zorder=6
                    )
                    ax.text(
                        lx * 1.12,
                        ly * 1.12,
                        str(feat),
                        color="#800000",
                        fontsize=f_size - 3,
                        fontweight="bold",
                        ha="center",
                        va="center",
                        zorder=7,
                        bbox=dict(boxstyle="round,pad=0.2", facecolor="white", edgecolor="#B22222", alpha=0.85, lw=0.6)
                    )

            ax.axvline(0, color="gray", linestyle="--", linewidth=0.8, alpha=0.7)
            ax.axhline(0, color="gray", linestyle="--", linewidth=0.8, alpha=0.7)
            if x_lims: ax.set_xlim(x_lims)
            if y_lims: ax.set_ylim(y_lims)
            ax.legend(bbox_to_anchor=(1.02, 1), loc='upper left', fontsize=f_size-2, title="Treatments")
            ax.set_title(self.editor_title_var.get(), fontsize=f_size, fontweight="bold")
            ax.set_xlabel(self.editor_xlabel_var.get(), fontsize=f_size - 1)
            ax.set_ylabel(self.editor_ylabel_var.get(), fontsize=f_size - 1)
            sns.despine()
            plt.tight_layout()
            self._last_ellipses_df = df_plot.copy().reset_index(drop=True)
            self.editor_fig = fig
            self.editor_canvas = FigureCanvasTkAgg(
                fig, master=self.editor_plot_container
            )
            self.editor_canvas.draw()
            self.editor_canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)

            def on_canvas_click(event):
                if not event.dblclick or self.editor_target_type != "ellipses":
                    return
                if event.inaxes is None or not hasattr(self, "_last_ellipses_df"):
                    return
                df_pts = self._last_ellipses_df
                if df_pts is None or df_pts.empty:
                    return
                xlim = event.inaxes.get_xlim()
                ylim = event.inaxes.get_ylim()
                dx_scale = max(abs(xlim[1] - xlim[0]), 1e-9)
                dy_scale = max(abs(ylim[1] - ylim[0]), 1e-9)
                px = pd.to_numeric(df_pts["PC1"], errors="coerce")
                py = pd.to_numeric(df_pts["PC2"], errors="coerce")
                dist = np.hypot(
                    (px - event.xdata) / dx_scale, (py - event.ydata) / dy_scale
                )
                idx_min = dist.idxmin()
                if pd.isna(dist.loc[idx_min]) or dist.loc[idx_min] > 0.05:
                    return
                self.show_point_details_popup(df_pts.loc[idx_min])

            self.editor_canvas.mpl_connect("button_press_event", on_canvas_click)
            return

        elif pt == "heatmap":
            plt.close(fig)
            feat_cols = [c for c in ["Area", "Perimeter", "Circularity", "Roughness", "Aspect_Ratio"] if c in df.columns]
            
            if "Time_Num" not in df.columns and "Time" in df.columns:
                df["Time_Num"] = df["Time"].astype(str).str.replace(",", ".", regex=False).str.extract(r"(\d+(?:\.\d+)?)")[0].astype(float).fillna(0)

            ftype = self.heatmap_filter_type.get() if hasattr(self, 'heatmap_filter_type') else "All Data"
            fval = self.heatmap_filter_val.get() if hasattr(self, 'heatmap_filter_val') else "All"
            for col in feat_cols:
                df_plot[col] = pd.to_numeric(df_plot[col].astype(str).str.replace(",", ".", regex=False),errors="coerce")

            if ftype == "By Specific Treatment" and fval != "All":
                df_plot = df_plot[df_plot["Treatment"].astype(str) == fval]
                grouped = df_plot.groupby(["Time", "Time_Num"])[feat_cols].mean().reset_index()
                order_mode = self.heatmap_order_var.get() if hasattr(self, 'heatmap_order_var') else "Treatment → Time"
                row_clust = (order_mode == "Hierarchical (Full Clustering)")
                if order_mode == "Treatment → Time":
                    if hasattr(self, "bio_trt_order") and self.bio_trt_order:
                        grouped["Treatment"] = pd.Categorical(grouped["Treatment"], categories=self.bio_trt_order, ordered=True)
                    grouped = grouped.sort_values(by=["Treatment", "Time_Num"])
                elif order_mode == "Time → Treatment":
                    if hasattr(self, "bio_trt_order") and self.bio_trt_order:
                        grouped["Treatment"] = pd.Categorical(grouped["Treatment"], categories=self.bio_trt_order, ordered=True)
                    grouped = grouped.sort_values(by=["Time_Num", "Treatment"])
                if not row_clust:
                    grouped = grouped.sort_values(by="Time_Num")
                grouped["Condition"] = grouped["Time"].astype(str)
            elif ftype == "By Specific Time" and fval != "All":
                df_plot = df_plot[df_plot["Time"].astype(str) == fval]
                grouped = df_plot.groupby(["Treatment"])[feat_cols].mean().reset_index()
                order_mode = self.heatmap_order_var.get()
                row_clust = (order_mode == "Hierarchical (Full Clustering)")
                if not row_clust:
                    grouped = grouped.sort_values(by="Treatment")
                grouped["Condition"] = grouped["Treatment"].astype(str)
            else:
                grouped = df_plot.groupby(["Treatment", "Time", "Time_Num"])[feat_cols].mean().reset_index()
                order_mode = self.heatmap_order_var.get() if hasattr(self, 'heatmap_order_var') else "Treatment → Time"
                row_clust = (order_mode == "Hierarchical (Full Clustering)")
                if order_mode == "Treatment → Time":
                    grouped = grouped.sort_values(by=["Treatment", "Time_Num"])
                elif order_mode == "Time → Treatment":
                    grouped = grouped.sort_values(by=["Time_Num", "Treatment"])
                grouped["Condition"] = grouped["Treatment"].astype(str) + " (" + grouped["Time"].astype(str) + ")"

            if grouped.empty or len(grouped) < 2:
                return
            mat_data = grouped.set_index("Condition")[feat_cols]
            z_means = (mat_data - mat_data.mean()) / mat_data.std().replace(0, 1)
            g = sns.clustermap(
                z_means,
                row_cluster=row_clust,
                col_cluster=True,
                cmap="vlag",
                figsize=(8.0, 6.0),
                dendrogram_ratio=(0.15, 0.2),
                cbar_pos=(0.02, 0.78, 0.03, 0.15),
                linewidths=0.5,
                yticklabels=True,
                xticklabels=True
            )
            g.ax_heatmap.set_title(self.editor_title_var.get(), fontsize=f_size, fontweight="bold", pad=15)
            g.ax_heatmap.set_xlabel(self.editor_xlabel_var.get(), fontsize=f_size - 1)
            g.ax_heatmap.set_ylabel(self.editor_ylabel_var.get(), fontsize=f_size - 1)

            self.editor_fig = g.figure
            self.editor_canvas = FigureCanvasTkAgg(g.figure, master=self.editor_plot_container)
            self.editor_canvas.draw()
            self.editor_canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
            return

        elif pt == "loadings" and self.bio_loadings_df is not None:
            plt.close(fig)
            exp_var = df.attrs.get("explained_variance_ratio", None)
            if self.editor_show_pc_pct.get() and exp_var is not None and len(exp_var) >= 2:
                pc1_title = f"PC1 ({float(exp_var[0]) * 100:.2f}%)"
                pc2_title = f"PC2 ({float(exp_var[1]) * 100:.2f}%)"
            else:
                pc1_title = "PC1 Loadings"
                pc2_title = "PC2 Loadings"

            fig, axes = plt.subplots(1, 2, figsize=(8.0, 5.5), dpi=100, sharey=True)
            self.bio_loadings_df["PC1_Loading"].plot(kind="barh", ax=axes[0], color="#2b5c8f")
            axes[0].set_title(pc1_title, fontweight="bold", fontsize=f_size)
            axes[0].axvline(0, color="gray", linestyle="--", linewidth=0.8)
            axes[0].set_xlabel(self.editor_xlabel_var.get(), fontsize=f_size-1)
            
            self.bio_loadings_df["PC2_Loading"].plot(kind="barh", ax=axes[1], color="#e07a5f")
            axes[1].set_title(pc2_title, fontweight="bold", fontsize=f_size)
            axes[1].axvline(0, color="gray", linestyle="--", linewidth=0.8)
            axes[1].set_xlabel(self.editor_xlabel_var.get(), fontsize=f_size-1)
            if x_lims:
                axes[0].set_xlim(x_lims)
                axes[1].set_xlim(x_lims)
            plt.tight_layout()
            self.editor_fig = fig
            self.editor_canvas = FigureCanvasTkAgg(fig, master=self.editor_plot_container)
            self.editor_canvas.draw()
            self.editor_canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
            return

        ax.set_title(self.editor_title_var.get(), fontsize=f_size, fontweight="bold")
        ax.set_xlabel(self.editor_xlabel_var.get(), fontsize=f_size-1)
        ax.set_ylabel(self.editor_ylabel_var.get(), fontsize=f_size-1)
        sns.despine()
        plt.tight_layout()

        self.editor_fig = fig
        self.editor_canvas = FigureCanvasTkAgg(fig, master=self.editor_plot_container)
        self.editor_canvas.draw()
        self.editor_canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)

    def show_point_details_popup(self, row):
      pop = tk.Toplevel(self.root)
      img_label = row.get("Image", "Instance")
      pop.title(f"Instance Details — {img_label}")
      pop.geometry("420x420")
      pop.transient(self.root)

      frame = ttk.Frame(pop, padding=10)
      frame.pack(fill=tk.BOTH, expand=True)

      pc1_val = row.get("PC1", None)
      pc2_val = row.get("PC2", None)
      coords_txt = (
          f"Cartesian Coordinates:  PC1 = {float(pc1_val):.5f}  |  PC2 ="
          f" {float(pc2_val):.5f}"
          if pd.notna(pc1_val) and pd.notna(pc2_val)
          else "Cartesian Coordinates: N/A"
      )
      ttk.Label(
          frame, text=coords_txt, font=("Arial", 9, "bold"), foreground="#005580"
      ).pack(anchor="w", pady=(0, 8))

      txt = tk.Text(frame, wrap=tk.WORD, font=("Consolas", 9))
      txt.pack(fill=tk.BOTH, expand=True)
      for col_name, val in row.items():
        txt.insert(tk.END, f"{col_name}: {val}\n")
      txt.config(state=tk.DISABLED)

      ttk.Button(pop, text="Close", command=pop.destroy).pack(pady=(8, 0))

    def save_editor_plot_overwrite(self):
        out_dir = Path(self.var_bio_out_dir.get())
        pt = self.editor_target_type
        if not out_dir.exists() or self.editor_fig is None: return

        if pt == "trajectory":
            target_path = out_dir / "PCA_Trajectory_Map.png"
            desc = "Customized Spheroid Morphological Trajectory Map."
        elif pt == "ellipses":
            target_path = out_dir / "PCA_Confidence_Ellipses.png"
            desc = "Customized PCA 95% Confidence Ellipses Plot."
        elif pt == "heatmap":
            ftype = self.heatmap_filter_type.get() if hasattr(self, 'heatmap_filter_type') else "All Data"
            fval = self.heatmap_filter_val.get() if hasattr(self, 'heatmap_filter_val') else "All"

            if ftype in ["By Specific Treatment", "By Specific Time"] and fval != "All":
                clean_tag = fval.replace(" ", "_").replace("/", "_")
                default_name = f"PCA_Heatmap_{clean_tag}.png"
                chosen_file = filedialog.asksaveasfilename(
                    initialdir=str(out_dir),
                    initialfile=default_name,
                    defaultextension=".png",
                    filetypes=[("PNG Image", "*.png")]
                )
                if not chosen_file:
                    return
                target_path = Path(chosen_file)
                desc = f"Customized Hierarchical ClusterMap ({ftype}: {fval})."
            else:
                target_path = out_dir / "PCA_Hierarchical_Heatmap.png"
                desc = "Customized Hierarchical ClusterMap (All Data)."
        elif pt == "loadings":
            target_path = out_dir / "PCA_Loadings_Plot.png"
            desc = "Customized PCA Variable Loadings (Weights) plot."
        else:
            return

        self.editor_fig.savefig(target_path, dpi=300, bbox_inches="tight")
        inject_png_metadata(target_path, desc)
        print(f"[SUCCESS] Image updated and re-authenticated: {target_path.name}")
        messagebox.showinfo("Saved", f"Plot successfully updated and authenticated:\n{target_path.name}")

    def open_image_folder_mapper(self):
        df = self.bio_pca_df if self.bio_pca_df is not None else self.bio_cleaned_df
        if df is None or "Spreadsheet" not in df.columns:
            messagebox.showwarning("Notice", "Please execute the PCA Analysis pipeline first.")
            return

        unique_spreadsheets = sorted(df["Spreadsheet"].dropna().unique().tolist())
        if not unique_spreadsheets:
            messagebox.showwarning("Notice", "No spreadsheets found in the current dataset.")
            return

        map_win = tk.Toplevel(self.root)
        map_win.title("Map Dataset Spreadsheets to Image Folders")
        map_win.geometry("680x380")
        map_win.transient(self.root)
        map_win.grab_set()

        ttk.Label(
            map_win, 
            text="Assign the corresponding image output folder for each spreadsheet in the dataset:", 
            font=("Arial", 9, "bold")
        ).pack(anchor="w", padx=15, pady=(15, 5))

        frame_list = ttk.Frame(map_win)
        frame_list.pack(fill=tk.BOTH, expand=True, padx=15, pady=5)

        tree = ttk.Treeview(frame_list, columns=("Spreadsheet", "FolderPath"), show="headings", selectmode="browse")
        tree.heading("Spreadsheet", text="Spreadsheet File")
        tree.heading("FolderPath", text="Mapped Output Folder")
        tree.column("Spreadsheet", width=220)
        tree.column("FolderPath", width=400)
        tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        scrollbar = ttk.Scrollbar(frame_list, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        for sheet_name in unique_spreadsheets:
            curr_folder = self.bio_image_folders.get(sheet_name, "")
            if not curr_folder and hasattr(self, "bio_active_files"):
                for f_path in self.bio_active_files:
                    if Path(f_path).name == sheet_name:
                        auto_cand_cm = Path(f_path).parent / f"{Path(f_path).stem}_CarcinoMeter"
                        auto_cand = Path(f_path).parent / f"{Path(f_path).stem}"
                        if auto_cand_cm.is_dir(): curr_folder = str(auto_cand_cm)
                        elif auto_cand.is_dir(): curr_folder = str(auto_cand)
                        break

            tree.insert("", "end", values=(sheet_name, curr_folder))

        def assign_folder():
            sel = tree.selection()
            if not sel: return
            folder = filedialog.askdirectory(title="Select Output Folder with Quantified Images", parent=map_win)
            if folder:
                item = sel[0]
                sheet = tree.item(item, "values")[0]
                p_folder = Path(folder)
                sheet_images = df[df["Spreadsheet"] == sheet]["Image"].dropna().unique().tolist()
                missing = []
                for img_name in sheet_images:
                    base_n = Path(img_name).stem
                    has_quant = (p_folder / f"{base_n}_quantified.png").exists()
                    has_detail = (p_folder / f"{base_n}_detail.png").exists()
                    if not (has_quant or has_detail):
                        missing.append(img_name)

                if missing:
                    tree.item(item, values=(sheet, f"⚠ Incomplete ({len(missing)} missing images)"))
                    messagebox.showerror(
                        "Folder Verification Failed",
                        f"The selected folder does not contain all required images for '{sheet}'.\n\n"
                        f"Missing images: {len(missing)} of {len(sheet_images)}\n"
                        f"Example missing: {missing[0]}",
                        parent=map_win
                    )
                else:
                    tree.item(item, values=(sheet, folder))
                    messagebox.showinfo("Verified", f"✓ All {len(sheet_images)} images verified successfully in folder!", parent=map_win)

        def save_mapping():
            mapped_count = 0
            for item in tree.get_children():
                sheet, folder = tree.item(item, "values")
                if folder and not folder.startswith("⚠") and Path(folder).is_dir():
                    self.bio_image_folders[sheet] = folder
                    mapped_count += 1
            
            map_win.destroy()
            total = len(unique_spreadsheets)
            if mapped_count == total:
                self.lbl_folders_status.config(text=f"✓ All {total} dataset folders mapped successfully.", foreground="green")
                self.btn_open_matrix_median.config(state=tk.NORMAL)
                self.btn_open_matrix_manual.config(state=tk.NORMAL)
            else:
                self.lbl_folders_status.config(text=f"⚠ Mapped {mapped_count}/{total} folders.", foreground="orange")

        btn_bar = ttk.Frame(map_win)
        btn_bar.pack(fill=tk.X, padx=15, pady=10)
        ttk.Button(btn_bar, text="Browse Folder for Selected...", command=assign_folder).pack(side=tk.LEFT)
        ttk.Button(btn_bar, text="Confirm & Save", style="Accent.TButton", command=save_mapping).pack(side=tk.RIGHT)

    def show_auto(self):
        if not self.img_list: 
            messagebox.showerror("Error", "Load images.")
            return
        self.f_menu.place_forget()
        self.f_auto.pack(fill=tk.BOTH, expand=True)
        self.lbl_prog.config(text=f"Ready ({len(self.img_list)} images)")

    def _collect_matrix_dataset_all(self, mode="median"):
        df = self.bio_pca_df if self.bio_pca_df is not None else self.bio_cleaned_df
        if df is None:
            return None, [], [], {}, {}

        if "Time_Num" not in df.columns and "Time" in df.columns:
            df["Time_Num"] = (df["Time"].astype(str).str.replace(",", ".", regex=False)
                              .str.extract(r"(\d+(?:\.\d+)?)")[0].astype(float).fillna(0))

        trts = sorted([t for t in df["Treatment"].dropna().unique().tolist() if str(t)])
        times = df.sort_values("Time_Num")["Time"].dropna().unique().tolist()
        
        cell_candidates = {}
        grid_data = {}
        audit_records = {}

        def load_spheroid_fast(img_name, folder):
            base_n = Path(img_name).stem
            detail_cand = Path(folder) / f"{base_n}_detail.png"
            quant_cand = Path(folder) / f"{base_n}_quantified.png"
            
            im_gray = None
            orig_area_px = None

            target_meta_file = quant_cand if quant_cand.exists() else (detail_cand if detail_cand.exists() else None)
            if target_meta_file:
                try:
                    with Image.open(target_meta_file) as im_meta:
                        desc = im_meta.info.get("Description", "")
                        if "Base Area:" in desc:
                            area_str = desc.split("Base Area:")[1].split("px")[0].strip()
                            orig_area_px = float(area_str)
                except Exception:
                    pass

            if detail_cand.exists():
                f_det = cv2_imread_unicode(str(detail_cand), flags=cv2.IMREAD_GRAYSCALE)
                if f_det is not None:
                    h_f, w_f = f_det.shape[:2]
                    panel = f_det[:, :w_f // 3]
                    top_cut = int(h_f * 0.14)
                    im_gray = panel[top_cut:, :]
            elif quant_cand.exists():
                im_gray = cv2_imread_unicode(str(quant_cand), flags=cv2.IMREAD_GRAYSCALE)

            if im_gray is not None and (orig_area_px is None or orig_area_px <= 0):
                try:
                    _, th = cv2.threshold(im_gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
                    cnts, _ = cv2.findContours(th, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                    if cnts:
                        orig_area_px = float(max(cv2.contourArea(c) for c in cnts))
                except Exception:
                    orig_area_px = None

            return im_gray, orig_area_px

        for trt in trts:
            for t_val in times:
                sub = df[(df["Treatment"] == trt) & (df["Time"] == t_val)]
                if sub.empty:
                    continue

                if mode == "median":
                    if "PC1" in sub.columns:
                        med_pc1 = sub["PC1"].median()
                        chosen_row = sub.iloc[(sub["PC1"] - med_pc1).abs().argsort()[:1]].iloc[0]
                        pc1_val = float(chosen_row["PC1"])
                    else:
                        chosen_row = sub.iloc[0]
                        pc1_val = None

                    sheet = str(chosen_row.get("Spreadsheet", "N/A"))
                    img_name = str(chosen_row.get("Image", "N/A"))
                    try:
                        area_df_val = float(str(chosen_row.get("Area", 0)).replace(',', '.'))
                    except (ValueError, TypeError):
                        area_df_val = 0.0
                    folder = self.bio_image_folders.get(sheet, "")
                    
                    if folder:
                        im_gray, area_px = load_spheroid_fast(img_name, folder)
                        if im_gray is not None:
                            grid_data[(trt, t_val)] = im_gray
                            audit_records[(trt, t_val)] = {
                                "Image": img_name,
                                "Spreadsheet": sheet,
                                "PC1": pc1_val,
                                "Folder": folder,
                                "Area_DF": area_df_val,
                                "Area_Px": area_px
                            }

                else:
                    cands = []
                    for _, row in sub.iterrows():
                        sheet = str(row.get("Spreadsheet", "N/A"))
                        img_name = str(row.get("Image", "N/A"))
                        folder = self.bio_image_folders.get(sheet, "")
                        if not folder:
                            continue
                        pc1_val = float(row["PC1"]) if "PC1" in row and pd.notna(row["PC1"]) else None
                        area_df_val = float(str(row.get("Area", 0)).replace(',', '.')) if pd.notnull(row.get("Area")) else 0.0
                        cands.append({
                            "Image": img_name,
                            "Spreadsheet": sheet,
                            "PC1": pc1_val,
                            "Folder": folder,
                            "Area_DF": area_df_val
                        })

                    if cands:
                        cell_candidates[(trt, t_val)] = cands
                        if "PC1" in sub.columns:
                            med_pc1 = sub["PC1"].median()
                            best_cand = min(cands, key=lambda c: abs((c["PC1"] if c["PC1"] is not None else 0) - med_pc1))
                        else:
                            best_cand = cands[0]

                        im_gray, area_px = load_spheroid_fast(best_cand["Image"], best_cand["Folder"])
                        if im_gray is not None:
                            grid_data[(trt, t_val)] = im_gray
                            audit_records[(trt, t_val)] = {
                                "Image": best_cand["Image"],
                                "Spreadsheet": best_cand["Spreadsheet"],
                                "PC1": best_cand["PC1"],
                                "Folder": best_cand["Folder"],
                                "Area_DF": best_cand["Area_DF"],
                                "Area_Px": area_px
                            }
        return grid_data, trts, times, audit_records, cell_candidates

    def open_matrix_editor_median(self):
        grid_data, trts, times, audit_records, _ = self._collect_matrix_dataset_all(mode="median")
        if not grid_data:
            messagebox.showwarning("Warning", "Could not load images from mapped folders.")
            return
        MatrixEditorWindow(self.root, self, grid_data, trts, times, audit_records, mode="median")

    def open_matrix_editor_manual(self):
        grid_data, trts, times, audit_records, cell_cands = self._collect_matrix_dataset_all(mode="manual")
        if not grid_data:
            messagebox.showwarning("Warning", "Could not load images from mapped folders.")
            return
        MatrixEditorWindow(self.root, self, grid_data, trts, times, audit_records, mode="manual", candidates=cell_cands)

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
            self.ai_model = None
            self.ai_onnx_path = ""
            self.ai_json_path = ""
            self.var_ai_status.set("No AI model loaded")
            self.var_filter.set("Bilateral")
            self._last_valid_filter = "Bilateral"
            self.ai_subframe.pack_forget()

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
        active_ai = self.ai_model if self.var_filter.get() == "AI Model" else None
        if self.var_filter.get() == "AI Model" and active_ai is None:
            messagebox.showwarning("AI Model Required", "Please load a model (.onnx + .json) first.")
            return
        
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
            save_mask_image=self.var_mask_img.get(),
            processing_mode="Manual", analysis_mode=self.var_mode.get().lower(),
            ui_mode=self.analysis_mode.get(), denoise_filter=self.var_filter.get(),
            ai_model=active_ai,
        )
        self.display_img(v_img)
        
        self.save_csv(rows_list, out, "Manual", csv_format=self.var_csv.get(), folder_name=str(f))
        print("Manual result saved.")

    def run_auto(self): 
        if not hasattr(self, 'is_running'): self.is_running = False
        if not hasattr(self, 'abort_requested'): self.abort_requested = False
        if self.is_running:
            return
        active_ai = self.ai_model if self.var_filter.get() == "AI Model" else None
        if self.var_filter.get() == "AI Model" and active_ai is None:
            messagebox.showwarning("AI Model Required", "Please load a model (.onnx + .json) first.")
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
            'csv_format': self.var_csv.get(),
            'clean_img': self.var_clean_img.get(),
            'mask_img': self.var_mask_img.get(),
            'ui_mode': self.analysis_mode.get(),
            'denoise_filter': self.var_filter.get(),
            'ai_model': active_ai,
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
                    save_mask_image=settings.get('mask_img', False),
                    analysis_mode=settings['mode'].lower(),
                    ui_mode=settings['ui_mode'],
                    denoise_filter=settings.get("denoise_filter", "Bilateral"),
                    ai_model=settings.get("ai_model")
                )
                return rows_list
            except Exception as e:
                print(f"Internal error processing {p.name}: {e}")
                return []
        completed = 0

        if settings.get("ai_model") is not None:
            allocated_cores = 1
            print(f"Batch mode active for {settings['ai_model'].get_filter_label()} (ONNX Runtime manages CPU threads).")
        else:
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
            "Image", "Analysis_Mode", "Processing_Type", "Filter", "Object_ID",
            "Area_px", "Area_mm2", "Diameter_px", "Diameter_mm", "Perimeter_px", "Perimeter_mm", 
            "Sm_Perimeter_px", "Sm_Perimeter_mm", "Height_px", "Height_mm", "Width_px", "Width_mm", 
            "Circularity", "Roughness", "Aspect_Ratio",
        ]
        c_valid = [c for c in cols if c in final.columns]
        final = final[c_valid]
        
        num_cols = final.select_dtypes(include=[np.number]).columns
        for col in num_cols:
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

    def on_close_app(self):
        sys.stdout = getattr(self, 'orig_stdout', sys.__stdout__)
        sys.stderr = getattr(self, 'orig_stderr', sys.__stderr__)

        # Stops QueueLogger scheduler
        if hasattr(self, 'logger_handler') and self.logger_handler:
            self.logger_handler.stop()

        # Close log file
        if hasattr(self, 'log_handle') and self.log_handle:
            try:
                self.log_handle.close()
            except Exception:
                pass

        # Closes all open Matplotlib figures.
        try:
            plt.close('all')
        except Exception:
            pass

        # Destroy the window and close the application
        try:
            self.root.destroy()
        except Exception:
            pass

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
