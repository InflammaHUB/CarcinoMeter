# =============================================================================
# INFLAMMAHUB: CarcinoMeter (v1.0)
# Author: Beatriz Carvalho <beacarvalho@biof.ufrj.br>
# Description: Advanced image analysis tool for organoids quantification.
# =============================================================================

# =============================================================================
# 1. IMPORTS & DEPENDENCIES
# =============================================================================
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
from ttkthemes import ThemedTk 
from PIL import Image, ImageTk  
import matplotlib
# Force 'Agg' backend: CRITICAL for thread safety, prevents crashes when processing images in a secondary thread without a display environment.
matplotlib.use('Agg') 
import matplotlib.pyplot as plt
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
import logging
from datetime import datetime

# =============================================================================
# 2. GLOBAL VARIABLES
# =============================================================================
version = '1.0.0'

# =============================================================================
# 3. UTILITY FUNCTIONS
# Helper functions for file I/O and system paths
# =============================================================================
def cv2_imread_unicode(filename, flags=cv2.IMREAD_COLOR):
    """
    Reads an image from a path containing unicode characters.
    Standard cv2.imread fails with non-ASCII paths on Windows.
    """
    try:
        n = np.fromfile(filename, dtype=np.uint8)
        return cv2.imdecode(n, flags)
    except Exception as e:
        print(f"Error reading image: {e}")
        return None

def cv2_imwrite_unicode(filename, img, params=None):
    """
    Writes an image to a path containing unicode characters.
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
    Get absolute path to resource.
    """
    try:
        # Nuitka environment / Standard Python environment
        base_path = os.path.dirname(os.path.abspath(__file__))
    except NameError:
        # Fallback if __file__ is undefined
        base_path = os.path.abspath(".")
    
    return os.path.join(base_path, relative_path)

def open_help_file():
    """
    Locates and opens the external HTML help file in the default browser.
    """
    try:
        # Check if the file is inside the temp dir
        internal_help_path = get_resource_path("CarcinoHelp.html")
        # Check if the file is next to the script
        exe_dir = Path(sys.executable).parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent
        external_help_path = exe_dir / "CarcinoHelp.html"
        
        # Decide which one to use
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
        messagebox.showerror("Error", f"Could not open help:\n{e}")

# =============================================================================
# 4. LOGGING SYSTEM
# Handles thread-safe logging
# =============================================================================
class QueueLogger(logging.Handler):
    """
    Custom logging handler that redirects log messages to a thread-safe queue.
    The GUI then polls this queue to update the text widget.
    """
    def __init__(self, text_widget, file_handle):
        super().__init__()
        self.text_widget = text_widget
        self.file_handle = file_handle
        self.log_queue = queue.Queue()
        # Start polling the queue
        self.text_widget.after(100, self.process_queue)

    def emit(self, record):
        """Standard logging hook."""
        msg = self.format(record)
        self.log_queue.put(msg)
        self.write_to_file(msg)

    def write(self, msg): 
        """Redirects stdout/stderr print() calls."""
        # Allow separators and non-empty messages
        if msg.strip() or "_" in msg: 
            self.log_queue.put(msg.rstrip())
            self.write_to_file(msg.rstrip())
    
    def flush(self): 
        """Required for file compatibility."""
        if self.file_handle:
            self.file_handle.flush()

    def write_to_file(self, msg):
        """Writes the message to the persistent log file."""
        if self.file_handle:
            try:
                self.file_handle.write(f"{msg}\n")
                self.file_handle.flush()
            except Exception:
                pass

    def process_queue(self):
        """
        Polls the queue and updates the Tkinter widget.
        Must run on the main thread.
        """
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
            # Schedule the next check
            self.text_widget.after(100, self.process_queue)

# =============================================================================
# 5. CORE IMAGE PROCESSING LOGIC
# The main objective of the application: detects and measures organoids
# =============================================================================

def process_spheroid_image(img_origin, file_origin, mm_per_pixel, output_base_dir, save_output=True, out_color="color", draw_scale_bar=True, scale_bar_mm=1.0, save_clean_image=True, processing_mode="Automatic", analysis_mode="brightfield", log_callback=print):
    """
    Detects a organoid in the image, calculates morphology metrics, and generates visualizations.
    
    Args:
        img_origin: The OpenCV image array.
        file_origin: Filename of the image.
        mm_per_pixel: Calibration factor (0.0 if pixels only).
        output_base_dir: Directory to save results.
        save_output: Toggle file saving.
        out_color: 'color' or 'bw'/'grayscale'.
        draw_scale_bar: Toggle scale bar.
        scale_bar_mm: Size of the scale bar in mm.
        save_clean_image: Toggle saving the _clean.png output.
        processing_mode: 'Automatic' or 'Manual'.
        analysis_mode: 'brightfield' (dark object) or 'fluorescence' (bright object).
        log_callback: Function to handle print statements.
    
    Returns:
        row_result: Dictionary with calculated metrics.
        visual_img: The processed image with overlays.
    """
    if save_output:
        log_callback("_" * 45) 
        log_callback(f"Processing: {file_origin}")

    # --- Pre-processing ---
    # Convert to grayscale for thresholding
    gray_sphe = cv2.cvtColor(img_origin, cv2.COLOR_BGR2GRAY)
    # Apply Bilateral Filter to smooth noise while keeping edges sharp
    blur_sphe = cv2.bilateralFilter(gray_sphe, 9, 75, 75)

    # --- Segmentation (Thresholding) ---
    if analysis_mode == "fluorescence":
        # Standard threshold for bright objects on dark background
        _, thresh_sphe = cv2.threshold(blur_sphe, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    else:
        # Inverse threshold for dark objects on light background
        _, thresh_sphe = cv2.threshold(blur_sphe, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

    # --- Morphology (Cleaning) ---
    kernel_sphe = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
    # Remove small noise
    opened_sphe = cv2.morphologyEx(thresh_sphe, cv2.MORPH_OPEN, kernel_sphe, iterations=1)
    # Close small holes inside the object
    closed_sphe = cv2.morphologyEx(opened_sphe, cv2.MORPH_CLOSE, kernel_sphe, iterations=2)

    # --- Contour Detection ---
    contours_sphe, _ = cv2.findContours(closed_sphe, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    
    # Filter contours by area to ignore dust/debris
    min_area = 1000
    filtered_contours = [cnt for cnt in contours_sphe if cv2.contourArea(cnt) > min_area]
    
    # Find the most central contour (assumed to be the organoid)
    h, w = gray_sphe.shape
    center = np.array([w // 2, h // 2])
    
    sphe_found = None
    if filtered_contours:
        filtered_contours.sort(key=lambda cnt: np.linalg.norm(np.mean(cnt, axis=0)[0] - center))
        sphe_found = filtered_contours[0]

    # Initialize variables
    area_px, diam_px, perimeter_px, convex_hull_px, circularity, width_px, height_px, aspect_ratio = 0, 0, 0, 0, 0, 0, 0, 0
    visual_img = img_origin.copy()
    contour_img = img_origin.copy()
    clean_img = img_origin.copy()
    spheroid_bbox = None

    # --- Measurements ---
    if sphe_found is not None:
        area_px = cv2.contourArea(sphe_found)
        diam_px = 2 * np.sqrt(area_px / np.pi)
        perimeter_px = cv2.arcLength(sphe_found, True)
        
        # Rotated Bounding Rectangle (for precise Width/Height)
        rect = cv2.minAreaRect(sphe_found)
        box = cv2.boxPoints(rect)
        box = np.intp(box)
        spheroid_bbox = box
        
        (w_rect, h_rect) = rect[1]
        width_px = max(w_rect, h_rect)
        height_px = min(w_rect, h_rect)
        if width_px > 0: aspect_ratio = height_px / width_px
        
        # Convex Hull (used for circularity)
        hull = cv2.convexHull(sphe_found)
        convex_hull_px = cv2.arcLength(hull, True)
        if convex_hull_px > 0: circularity = (4 * np.pi * area_px) / (convex_hull_px ** 2)

        # --- Logging ---
        log_callback("Organoid detected:")
        if mm_per_pixel > 0:
            log_callback(f"   Area: {area_px * (mm_per_pixel**2):.2f} mm²")
            log_callback(f"   Diameter: {diam_px * mm_per_pixel:.2f} mm")
            log_callback(f"   Perimeter (Real | Hull): {perimeter_px * mm_per_pixel:.2f} | {convex_hull_px * mm_per_pixel:.2f} mm")
            log_callback(f"   Height (min) | Width (max) : {height_px * mm_per_pixel:.2f} | {width_px * mm_per_pixel:.2f} mm")
        else:
            log_callback(f"   Area: {area_px:.0f} px²")
            log_callback(f"   Diameter: {diam_px:.2f} px")
            log_callback(f"   Perimeter (Real | Hull): {perimeter_px:.2f} | {convex_hull_px:.2f} px")
            log_callback(f"   Height (min) | Width (max) : {height_px:.2f} | {width_px:.2f} px")
            
        log_callback(f"   Circularity (Hull-based): {circularity:.2f}")
        log_callback(f"   Aspect Ratio: {aspect_ratio:.2f}")

        # --- Drawing Graphics ---
        for img in [visual_img, contour_img]:
            cv2.drawContours(img, [sphe_found], -1, (255, 255, 0), 2) # Cyan (Perimeter) - Highlighted
            cv2.drawContours(img, [box], 0, (50, 0, 150), 2) # Red (Bounding Box)
            cv2.drawContours(img, [hull], -1, (128, 0, 128), 2) # Dark Purple (Convex Hull)

        # --- Text Overlay (On image) ---
        font = cv2.FONT_HERSHEY_SIMPLEX
        if mm_per_pixel > 0:
            # Prepare MM strings
            area_mm2 = area_px * (mm_per_pixel ** 2)
            diam_mm = diam_px * mm_per_pixel
            perimeter_mm = perimeter_px * mm_per_pixel
            convex_hull_mm = convex_hull_px * mm_per_pixel
            width_mm = width_px * mm_per_pixel
            height_mm = height_px * mm_per_pixel
            
            texts = [
                f"Area: {area_mm2:.2f} mm2",
                f"Diameter: {diam_mm:.2f} mm",
                f"Perimeter: {perimeter_mm:.2f} mm",
                f"Convex Hull: {convex_hull_mm:.2f} mm",
                f"Height (min): {height_mm:.2f} mm",
                f"Width (max): {width_mm:.2f} mm",
                f"Circularity: {circularity:.2f}",
                f"Aspect Ratio: {aspect_ratio:.2f}"
            ]
        else:
            # Prepare PX strings
            texts = [
                f"Area: {area_px:.0f} px2",
                f"Diameter: {diam_px:.0f} px",
                f"Perimeter: {perimeter_px:.0f} px",
                f"Convex Hull: {convex_hull_px:.0f} px",
                f"Height (min): {height_px:.0f} px",
                f"Width (max): {width_px:.0f} px",
                f"Circularity: {circularity:.2f}",
                f"Aspect Ratio: {aspect_ratio:.2f}"
            ]
        
        # Adjust positioning to keep text on screen
        tx = int(np.max(box[:, 0])) + 15
        ty = int(np.min(box[:, 1])) + 30
        if tx + 350 > w: tx = int(np.min(box[:, 0])) - 360
        if tx < 10: tx = 10
        if ty < 30: ty = 30

        for i, text in enumerate(texts):
            y_pos = ty + (i * 30)
            cv2.putText(visual_img, text, (tx, y_pos), font, 0.8, (255,255,255), 4) # Outline
            cv2.putText(visual_img, text, (tx, y_pos), font, 0.8, (0,0,0), 2) # Text
    else:
        if save_output: log_callback("No organoid detected.")

    # --- Scale Bar ---
    scale_drawn = False
    if draw_scale_bar and mm_per_pixel > 0 and scale_bar_mm > 0:
        bar_px = int(scale_bar_mm / mm_per_pixel)
        pad = 50
        
        # Position near the organoid or bottom-right
        if spheroid_bbox is not None:
            bx = int(np.max(spheroid_bbox[:, 0]))
            by = int(np.max(spheroid_bbox[:, 1]))
            x1 = bx - bar_px - pad
            y1 = by + pad
        else:
            x1, y1 = w - bar_px - pad, h - pad - 20

        # Clamp to image bounds
        x1 = max(pad, min(x1, w - pad - bar_px))
        y1 = max(pad, min(y1, h - pad - 10))
        x2 = x1 + bar_px

        text_bar = f"{scale_bar_mm} mm"
        (tw, th), _ = cv2.getTextSize(text_bar, font, 0.6, 2)
        tx = x1 + (bar_px - tw) // 2
        ty = y1 + th + 5

        for img in [visual_img, clean_img]:
            cv2.line(img, (x1, y1), (x2, y1), (0,0,0), 4)
            cv2.line(img, (x1, y1), (x2, y1), (255,255,255), 2)
            cv2.putText(img, text_bar, (tx, ty), font, 0.6, (0,0,0), 4)
            cv2.putText(img, text_bar, (tx, ty), font, 0.6, (255,255,255), 2)
        scale_drawn = True

    # --- Color Conversion for Output ---
    if out_color.lower() in ["bw", "grayscale", "greyscale"]:
        visual_img = cv2.cvtColor(visual_img, cv2.COLOR_BGR2GRAY)
        contour_img = cv2.cvtColor(contour_img, cv2.COLOR_BGR2GRAY)
        clean_img = cv2.cvtColor(clean_img, cv2.COLOR_BGR2GRAY)

    # --- Data Aggregation ---
    row_result = {"Image": file_origin, "Processing_Mode": processing_mode, "Area_px": area_px}
    f = mm_per_pixel
    if f > 0: row_result["Area_mm2"] = area_px * (f**2)
    
    row_result["Diameter_px"] = diam_px
    if f > 0: row_result["Diameter_mm"] = diam_px * f
    
    row_result["Perimeter_px"] = perimeter_px
    if f > 0: row_result["Perimeter_mm"] = perimeter_px * f
    
    row_result["Convex_Hull_px"] = convex_hull_px
    if f > 0: row_result["Convex_Hull_mm"] = convex_hull_px * f
    
    row_result["Height_px"] = height_px
    if f > 0: row_result["Height_mm"] = height_px * f
    
    row_result["Width_px"] = width_px
    if f > 0: row_result["Width_mm"] = width_px * f
    
    row_result["Circularity"] = circularity
    row_result["Aspect_Ratio"] = aspect_ratio

    # --- File Saving ---
    if save_output and output_base_dir:
        name_base = os.path.splitext(file_origin)[0]
        
        # Detail Plot (Original + Threshold + Contour)
        fig, axs = plt.subplots(1, 3, figsize=(12, 4))
        axs[0].imshow(cv2.cvtColor(img_origin, cv2.COLOR_BGR2RGB)); axs[0].set_title("Original"); axs[0].axis('off')
        axs[1].imshow(thresh_sphe, cmap='gray'); axs[1].set_title("Threshold"); axs[1].axis('off')
        
        if out_color.lower() in ["bw", "grayscale"]:
            axs[2].imshow(contour_img, cmap='gray')
        else:
            axs[2].imshow(cv2.cvtColor(contour_img, cv2.COLOR_BGR2RGB))
        axs[2].set_title("Validation"); axs[2].axis('off')
        
        plt.tight_layout()
        plt.savefig(os.path.join(output_base_dir, f"{name_base}_detail.png"))
        plt.close(fig)

        cv2_imwrite_unicode(os.path.join(output_base_dir, f"{name_base}_quantified.png"), visual_img)
        if scale_drawn and save_clean_image: 
            cv2_imwrite_unicode(os.path.join(output_base_dir, f"{name_base}_clean.png"), clean_img)

    return row_result, visual_img

# =============================================================================
# 6. CALIBRATION WINDOW
# Popup window for calculating the conversion factor from an image
# =============================================================================

class CalibrationWindow(tk.Toplevel):
    def __init__(self, parent, app_instance):
        super().__init__(parent)
        self.title("Pixel Scale Calculator")
        self.geometry("900x700")
        self.app_instance = app_instance
        self.scale = 1.0
        
        # UI Elements
        self.canvas = tk.Canvas(self, bg="#333", cursor="cross")
        self.canvas.pack(fill=tk.BOTH, expand=True)
        
        btn_frame = ttk.Frame(self)
        btn_frame.pack(fill=tk.X, pady=10)
        ttk.Button(btn_frame, text="Load Image (1mm)", command=self.load_image).pack(side=tk.LEFT, padx=10)
        ttk.Button(btn_frame, text="Reset Line", command=self.reset).pack(side=tk.LEFT)
        ttk.Button(btn_frame, text="Confirm & Save", style="Accent.TButton", command=self.confirm).pack(side=tk.RIGHT, padx=10)
        self.lbl_info = ttk.Label(btn_frame, text="Click & Drag to draw a 1mm line.")
        self.lbl_info.pack(side=tk.LEFT, padx=20)

        # Mouse bindings
        self.canvas.bind("<Button-1>", self.on_down)
        self.canvas.bind("<B1-Motion>", self.on_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_up)
        
        self.img_data, self.img_path, self.tk_img = None, None, None
        self.factor, self.start, self.end, self.line = 0.0, None, None, None

    def load_image(self):
        path = filedialog.askopenfilename(filetypes=[("Images", "*.jpg *.png *.tif")])
        if path:
            self.img_path = path
            self.img_data = cv2_imread_unicode(path)
            self.display()
    
    def display(self):
        if self.img_data is None: return
        h, w = self.img_data.shape[:2]
        # Fit image to canvas
        cw, ch = 880, 600
        scale = min(cw/w, ch/h)
        nw, nh = int(w*scale), int(h*scale)
        self.scale = scale
        img_r = cv2.resize(self.img_data, (nw, nh))
        self.tk_img = ImageTk.PhotoImage(Image.fromarray(cv2.cvtColor(img_r, cv2.COLOR_BGR2RGB)))
        self.canvas.config(width=nw, height=nh)
        self.canvas.create_image(0,0, anchor=tk.NW, image=self.tk_img)

    def on_down(self, e):
        if self.img_data is None: return
        self.start = (e.x, e.y)
        if self.line: self.canvas.delete(self.line)

    def on_drag(self, e):
        if self.start:
            if self.line: self.canvas.delete(self.line)
            self.line = self.canvas.create_line(self.start[0], self.start[1], e.x, e.y, fill="yellow", width=2)

    def on_up(self, e):
        if self.start:
            dist = np.sqrt((e.x - self.start[0])**2 + (e.y - self.start[1])**2)
            if dist < 5: return
            self.end = (e.x, e.y)
            self.factor = 1.0 / (dist / self.scale)
            self.lbl_info.config(text=f"Factor: {self.factor:.8f} mm/px")

    def reset(self):
        self.canvas.delete("all")
        self.display()
        self.factor = 0.0
        self.start = None

    def confirm(self):
        if self.factor > 0:
            factor_str = f"{self.factor:.8f}"
            pyperclip.copy(factor_str)
            self.save_calibration_image(factor_str)
            self.app_instance.set_factor(self.factor)
            messagebox.showinfo("Success", f"Factor: {factor_str} mm/px (Copied)\nImage saved.")
            self.destroy()
        else: messagebox.showerror("Error", "Draw line first.")

    def save_calibration_image(self, factor_str):
        if self.img_data is None or self.start is None or self.end is None: return
        # Map canvas coords back to image coords
        p1 = (int(self.start[0] / self.scale), int(self.start[1] / self.scale))
        p2 = (int(self.end[0] / self.scale), int(self.end[1] / self.scale))
        
        cali_out = self.img_data.copy()
        cv2.line(cali_out, p1, p2, (0, 0, 255), 2)
        
        line_px = np.sqrt((p2[0]-p1[0])**2 + (p2[1]-p1[1])**2)
        
        font = cv2.FONT_HERSHEY_SIMPLEX
        def draw_txt(img, txt, pos):
            cv2.putText(img, txt, pos, font, 1.5, (255, 255, 255), 6)
            cv2.putText(img, txt, pos, font, 1.5, (0, 0, 255), 3)
        draw_txt(cali_out, f"1mm = {line_px:.2f} px", (20, 50))
        draw_txt(cali_out, f"Factor = {factor_str} mm/px", (20, 110))
        
        if self.img_path:
            path_obj = Path(self.img_path)
            cv2_imwrite_unicode(str(path_obj.parent / f"{path_obj.stem}_calibrated.png"), cali_out)

# =============================================================================
# 7. MAIN APPLICATION CLASS
# Coordinates the GUI, state management, and processing threads
# =============================================================================

class CarcinoMeterApp:
    def __init__(self, root):
        self.root = root
        self.root.title(f"InflammaHUB: CarcinoMeter v{version}")
        self.root.geometry("1280x750")

        # --- App Icon ---
        try:
            icon_path = get_resource_path("icon.ico")
            if os.path.exists(icon_path):
                self.root.iconbitmap(icon_path)
        except Exception as e:
            print(f"Note: Could not load application window icon: {e}")
        
        # --- State Variables ---
        self.var_factor = tk.StringVar(master=self.root, value="0.0")
        self.var_folder = tk.StringVar(master=self.root)
        self.var_ext = tk.StringVar(master=self.root)
        self.var_csv = tk.StringVar(master=self.root, value="USA")
        self.var_mode = tk.StringVar(master=self.root, value="Brightfield")
        self.var_color = tk.StringVar(master=self.root, value="Color")
        
        self.var_scale_active = tk.BooleanVar(master=self.root, value=True)
        self.var_scale_len = tk.StringVar(master=self.root, value="1.0")
        self.var_clean_img = tk.BooleanVar(master=self.root, value=True)

        self.img_list = []
        self.filtered_img_list = []
        self.current_manual_path = None
        self.current_manual_data = None
        self.processed_img_display = None
        self.log_handle = None
        
        # Init sequence
        self.setup_file_logging()
        self.setup_ui()
        self.redirect_logging()
        print(f"Welcome to CarcinoMeter v{version}")
        print(f"Logs will be saved to: {self.log_file}")
        print("Setup settings to begin.")

    def get_safe_float(self, tk_var):
        """Safely converts text input to float, handling commas."""
        try: return float(tk_var.get().replace(',', '.'))
        except ValueError: return 0.0

    def setup_file_logging(self):
        """Creates the log directory and file with timestamp."""
        try:
            log_dir = Path.home() / "Documents" / "Carcinologs"
            os.makedirs(log_dir, exist_ok=True)
            now = datetime.now()
            self.log_file = log_dir / f"log_{now.strftime('%Y-%m-%d_%H-%M-%S')}.txt"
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
        # === LEFT PANEL ===
        left = ttk.Frame(self.root, width=360, padding=10)
        left.pack(side=tk.LEFT, fill=tk.Y)
        left.pack_propagate(False) # Fixed width

        # Header
        h_frame = ttk.Frame(left); h_frame.pack(fill=tk.X, pady=(0, 10))
        ttk.Label(h_frame, text="I N F L A M M A H U B", font=("Arial", 16, "bold"), foreground="#CC0000").pack(anchor=tk.CENTER)
        ttk.Label(h_frame, text="CarcinoMeter", font=("Arial", 24, "bold"), foreground="#333").pack(anchor=tk.CENTER, pady=5)
        ttk.Label(h_frame, text=f"Version {version}", font=("Arial", 9), foreground="gray").pack(anchor=tk.CENTER)
        ttk.Separator(left).pack(fill=tk.X, pady=5)

        # Tools
        t_frame = ttk.Frame(left); t_frame.pack(fill=tk.X)
        for txt, cmd in [("Reset", self.reset_app), ("Help", open_help_file), ("Contact", self.contact_author)]:
            ttk.Button(t_frame, text=txt, command=cmd).pack(side=tk.LEFT, expand=True, fill=tk.X, padx=1)

        # Settings
        set_frame = ttk.LabelFrame(left, text="Settings", padding=10); set_frame.pack(fill=tk.X, pady=10)

        # Factor
        fr = ttk.Frame(set_frame); fr.pack(fill=tk.X, pady=2)
        ttk.Label(fr, text="Conversion Factor:").pack(side=tk.LEFT)
        self.entry_factor = ttk.Entry(fr, textvariable=self.var_factor, width=15)
        self.entry_factor.pack(side=tk.RIGHT)
        ttk.Button(set_frame, text="Generate Factor...", command=self.open_calibrator).pack(fill=tk.X, pady=2)

        # Config Grid
        g_frame = ttk.Frame(set_frame); g_frame.pack(fill=tk.X, pady=5)
        g_frame.columnconfigure(1, weight=1)
        ttk.Label(g_frame, text="CSV Format:").grid(row=0, column=0, sticky="w", pady=2)
        ttk.Combobox(g_frame, textvariable=self.var_csv, values=["USA", "BRA"], width=8, state="readonly").grid(row=0, column=1, sticky="e")
        ttk.Label(g_frame, text="File Extension:").grid(row=1, column=0, sticky="w", pady=2)
        ttk.Entry(g_frame, textvariable=self.var_ext, width=10).grid(row=1, column=1, sticky="e")
        ttk.Label(g_frame, text="Analysis Mode:").grid(row=2, column=0, sticky="w", pady=2)
        ttk.Combobox(g_frame, textvariable=self.var_mode, values=["Brightfield", "Fluorescence"], width=12, state="readonly").grid(row=2, column=1, sticky="e")
        ttk.Label(g_frame, text="Output Color:").grid(row=3, column=0, sticky="w", pady=2)
        ttk.Combobox(g_frame, textvariable=self.var_color, values=["Color", "Grayscale"], width=12, state="readonly").grid(row=3, column=1, sticky="e")

        # Scale Bar Checkbox
        sb_frame = ttk.Frame(set_frame); sb_frame.pack(fill=tk.X, pady=5)
        ttk.Checkbutton(sb_frame, text="Scale Bar", variable=self.var_scale_active, command=self.toggle_scale_entry).pack(side=tk.LEFT)
        self.entry_scale = ttk.Entry(sb_frame, textvariable=self.var_scale_len, width=5)
        self.entry_scale.pack(side=tk.RIGHT)
        ttk.Label(sb_frame, text="Size(mm):").pack(side=tk.RIGHT)

        # Clean Images Checkbox
        clean_frame = ttk.Frame(set_frame); clean_frame.pack(fill=tk.X, pady=(0, 5))
        self.chk_clean = ttk.Checkbutton(clean_frame, text="Generate Clean Images", variable=self.var_clean_img)
        self.chk_clean.pack(side=tk.LEFT)

        ttk.Button(left, text="Load Folder...", command=self.load_folder, style="Accent.TButton").pack(fill=tk.X, pady=5)

        # Log Panel
        log_frame = ttk.LabelFrame(left, text="Event Log", padding=5)
        log_frame.pack(side=tk.BOTTOM, fill=tk.BOTH, expand=True, pady=5)
        self.txt_log = tk.Text(log_frame, height=10, width=30, state=tk.DISABLED, font=("Courier New", 8))
        scr = ttk.Scrollbar(log_frame, command=self.txt_log.yview)
        self.txt_log.config(yscrollcommand=scr.set); self.txt_log.pack(side=tk.LEFT, fill=tk.BOTH, expand=True); scr.pack(side=tk.RIGHT, fill=tk.Y)

        # === RIGHT PANEL ===
        self.right_panel = ttk.Frame(self.root, padding=20); self.right_panel.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)
        
        # Create frames for different states
        self.f_menu = ttk.Frame(self.right_panel)
        self.f_auto = ttk.Frame(self.right_panel)
        self.f_manual = ttk.Frame(self.right_panel)
        
        # -- Menu UI --
        self.f_menu.place(relx=0.5, rely=0.5, anchor=tk.CENTER) # Center explicitly
        ttk.Label(self.f_menu, text="Processing Menu", font=("Arial", 18)).pack(pady=20)
        ttk.Button(self.f_menu, text="Automatic Batch Analysis", command=self.show_auto, width=30).pack(pady=10)
        ttk.Button(self.f_menu, text="Manual Processing", command=self.show_manual, width=30).pack(pady=10)
        self.lbl_status = ttk.Label(self.f_menu, text="Please load a folder first.", font=("Arial", 10, "italic")); self.lbl_status.pack(pady=20)

        # -- Auto UI --
        self.f_auto_center = ttk.Frame(self.f_auto); self.f_auto_center.place(relx=0.5, rely=0.5, anchor=tk.CENTER)
        ttk.Label(self.f_auto_center, text="Automatic Batch", font=("Arial", 14)).pack(pady=20)
        self.prog = ttk.Progressbar(self.f_auto_center, length=400, mode='determinate'); self.prog.pack(pady=20)
        self.lbl_prog = ttk.Label(self.f_auto_center, text="Ready"); self.lbl_prog.pack()
        ttk.Button(self.f_auto_center, text="Start", command=self.run_auto, style="Accent.TButton").pack(pady=20)
        ttk.Button(self.f_auto_center, text="Back", command=self.show_menu).pack()

        # -- Manual UI --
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

        self.show_menu()

    def toggle_scale_entry(self):
        if self.var_scale_active.get():
            self.entry_scale.config(state='normal')
            self.chk_clean.config(state='normal')
        else:
            self.entry_scale.config(state='disabled')
            self.chk_clean.config(state='disabled')

    def redirect_logging(self):
        h = QueueLogger(self.txt_log, self.log_handle)
        sys.stdout = h; sys.stderr = h

    # UI Switching Logic
    def show_menu(self): 
        self.f_auto.pack_forget()
        self.f_manual.pack_forget()
        # Use place() to re-center the menu
        self.f_menu.place(relx=0.5, rely=0.5, anchor=tk.CENTER)
        
    def show_auto(self):
        if not self.img_list: return messagebox.showerror("Error", "Load images.")
        self.f_menu.place_forget()
        self.f_auto.pack(fill=tk.BOTH, expand=True)
        self.lbl_prog.config(text=f"Ready ({len(self.img_list)} images)")
        
    def show_manual(self):
        if not self.img_list: return messagebox.showerror("Error", "Load images.")
        self.f_menu.place_forget()
        self.f_manual.pack(fill=tk.BOTH, expand=True)
        all_names = [p.name for p in self.img_list]
        self.combo_img['values'] = all_names
        self.filtered_img_list = all_names
        if self.img_list: self.combo_img.current(0); self.on_manual_sel()

    # === APP LOGIC ===
    def set_factor(self, v): self.var_factor.set(f"{v:.8f}"); print(f"User generated factor: {v:.8f}")
    def open_calibrator(self): CalibrationWindow(self.root, self)
    def contact_author(self): webbrowser.open("mailto:beacarvalho@biof.ufrj.br")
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
        
        self.img_list = sorted(list(Path(d).glob(f"*.{e}")))
        if not self.img_list: return messagebox.showerror("Error", "No images.")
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
        t = ImageTk.PhotoImage(Image.fromarray(cv2.cvtColor(i, cv2.COLOR_BGR2RGB)))
        self.lbl_img.config(image=t, text=""); self.lbl_img.image = t

    def resize_manual(self, e): 
        if self.processed_img_display is not None: self.display_img(self.processed_img_display)

    def measure_manual(self):
        if self.processed_img_display is None: return
        
        print(f"Manual processing started for {self.current_manual_path.name}")
        print(f"Settings: Brightness={self.sl_bri.get()}, Contrast={self.sl_con.get()}")
        
        f = Path(self.var_folder.get())
        out = f / f"{f.name}_CarcinoMeter"
        os.makedirs(out, exist_ok=True)
        factor = self.get_safe_float(self.var_factor)
        s_bar = self.get_safe_float(self.var_scale_len)
        
        row, v_img = process_spheroid_image(
            self.processed_img_display, self.current_manual_path.name, factor, out,
            save_output=True, out_color=self.var_color.get().lower(), 
            draw_scale_bar=self.var_scale_active.get(), scale_bar_mm=s_bar,
            save_clean_image=self.var_clean_img.get(),
            processing_mode="Manual", analysis_mode=self.var_mode.get().lower(), log_callback=print
        )
        self.display_img(v_img)
        self.save_csv([row], out, "Manual", csv_format=self.var_csv.get(), folder_name=str(f))
        print("Manual result saved.")

    def run_auto(self): 
        # Extract all GUI variables in the Main Thread before starting the background thread.
        settings = {
            'folder': self.var_folder.get(),
            'mode': self.var_mode.get(),
            'color': self.var_color.get(),
            'factor': self.get_safe_float(self.var_factor),
            'scale_len': self.get_safe_float(self.var_scale_len),
            'scale_active': self.var_scale_active.get(),
            'clean_img': self.var_clean_img.get(),
            'csv_format': self.var_csv.get()
        }
        
        # Reset progress bar before starting
        self.prog['maximum'] = len(self.img_list)
        self.prog['value'] = 0
        self.lbl_prog.config(text=f"0/{len(self.img_list)}")

        # Pass the extracted settings to the thread
        threading.Thread(target=self._thread_auto, args=(settings,), daemon=True).start()
    
    def _thread_auto(self, settings):
        print(f"Automatic batch started for folder: {settings['folder']}")
        print(f"Settings: Mode={settings['mode']}, Color={settings['color']}, Factor={settings['factor']}")
        
        f = Path(settings['folder'])
        out = f / f"{f.name}_CarcinoMeter"
        os.makedirs(out, exist_ok=True)
        rows = []
        factor = settings['factor']
        s_bar = settings['scale_len']

        for i, p in enumerate(self.img_list):
            img = cv2_imread_unicode(str(p))
            if img is None: continue
            r, _ = process_spheroid_image(
                img, p.name, factor, out,
                out_color=settings['color'].lower(),
                draw_scale_bar=settings['scale_active'], scale_bar_mm=s_bar,
                save_clean_image=settings['clean_img'],
                analysis_mode=settings['mode'].lower(), log_callback=print
            )
            rows.append(r)
            
            # Update GUI elements using .after() from the background thread
            self.root.after(0, self._update_prog_gui, i+1)
            
        self.save_csv(rows, out, "Auto", csv_format=settings['csv_format'], folder_name=settings['folder'])
        self.root.after(0, lambda: messagebox.showinfo("Done", "Batch complete."))

    def _update_prog_gui(self, val):
        """Helper to safely update the progress bar from the main thread"""
        self.prog['value'] = val
        self.lbl_prog.config(text=f"{val}/{len(self.img_list)}")

    def save_csv(self, rows, out_dir, suffix, csv_format, folder_name):
        name = f"{Path(folder_name).name}_Analysis.csv"
        path = out_dir / name
        sep = ";" if csv_format == "BRA" else ","
        dec = "," if csv_format == "BRA" else "."
        
        if path.exists():
            try:
                # Try reading with current separator
                old = pd.read_csv(path, sep=sep, decimal=dec)
                # Fallback check for wrong separator
                if 'Image' not in old.columns:
                    alt_sep = "," if sep == ";" else ";"
                    old = pd.read_csv(path, sep=alt_sep, decimal=dec)
                
                if 'Image' in old.columns:
                    new = pd.DataFrame(rows)
                    old.set_index('Image', inplace=True)
                    new.set_index('Image', inplace=True)
                    old.update(new)
                    final = pd.concat([old, new[~new.index.isin(old.index)]]).reset_index()
                else:
                    final = pd.concat([old, pd.DataFrame(rows)], ignore_index=True)
            except Exception:
                 final = pd.DataFrame(rows)
        else:
            final = pd.DataFrame(rows)
        
        cols = ["Image", "Processing_Mode", "Area_px", "Area_mm2", "Diameter_px", "Diameter_mm", "Perimeter_px", "Perimeter_mm", "Convex_Hull_px", "Convex_Hull_mm", "Height_px", "Height_mm", "Width_px", "Width_mm", "Circularity", "Aspect_Ratio"]
        c_valid = [c for c in cols if c in final.columns]
        final = final[c_valid]
        
        # Safe saving block that checks if the file is locked
        try:
            final.to_csv(path, index=False, sep=sep, decimal=dec, encoding='utf-8')
            print(f"CSV Saved: {name}")
        except PermissionError:
            print(f"_" * 45)
            print(f"*** ERROR: FILE ACCESS DENIED ***")
            print(f"Could not save results to {name}.")
            print(f"Please close the document and try processing again.")
            print(f"_" * 45)
            self.root.after(0, lambda: messagebox.showerror("File Access Error", f"Could not save data to {name}.\n\nPlease ensure the CSV file is NOT open in Excel or another program, then try again."))
        except Exception as e:
            print(f"*** ERROR saving CSV: {e} ***")

if __name__ == "__main__":
    try:
        # Instantiate explicitly to prevent the creation of a hidden/ghost background window
        from ttkthemes import ThemedTk
        root = ThemedTk(theme="arc")
    except Exception as e:
        import tkinter as tk
        root = tk.Tk()
        print(f"Fallback to standard Tk: {e}")
        
    try:
        style = ttk.Style(root)
        style.configure("Accent.TButton", font=("Helvetica", 10, "bold"))
        app = CarcinoMeterApp(root)
        root.mainloop()
    except Exception as e:
        import tkinter.messagebox
        tkinter.messagebox.showerror("Critical Error", f"{e}")