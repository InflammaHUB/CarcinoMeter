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
from PIL import Image, ImageTk

# =============================================================================
# 2. LAUNCHER
# =============================================================================
def get_resource_path(relative_path):
    try:
        base_path = sys._MEIPASS
    except Exception:
        try:
            base_path = os.path.dirname(os.path.abspath(__file__))
        except NameError:
            base_path = os.path.abspath(".")
    return os.path.join(base_path, relative_path)

def create_splash(root):
    splash = tk.Toplevel(root)
    splash.overrideredirect(True)
    art_path = get_resource_path("CarcinoArt.png")
    
    if os.path.exists(art_path):
        img = Image.open(art_path)
        w_img, h_img = img.size
        target_w = 420
        target_h = int((target_w / w_img) * h_img)
        img_resized = img.resize((target_w, target_h), Image.Resampling.LANCZOS)
        
        tk_img = ImageTk.PhotoImage(img_resized)
        lbl_img = tk.Label(splash, image=tk_img, bg="#ffffff")
        lbl_img.image = tk_img
        lbl_img.pack()
        
        w_win, h_win = target_w, target_h
    else:
        w_win, h_win = 350, 180
        lbl_txt = tk.Label(
            splash, 
            text="InflammaHUB: CarcinoMeter\n\nInitializing modules...", 
            font=("Arial", 11, "bold"), 
            bg="#ffffff", 
            fg="#333333"
        )
        lbl_txt.pack(expand=True, fill=tk.BOTH)

    sw = splash.winfo_screenwidth()
    sh = splash.winfo_screenheight()
    x = (sw - w_win) // 2
    y = (sh - h_win) // 2
    splash.geometry(f"{w_win}x{h_win}+{x}+{y}")
    splash.configure(bg="#ffffff")
    
    splash.update()
    return splash

if __name__ == "__main__":
    root = tk.Tk()
    root.withdraw()
    splash_win = create_splash(root)
    import CarcinoMeter_v1 as cm

    try:
        from ttkthemes import ThemedStyle
        style = ThemedStyle(root)
        style.set_theme("arc")
        style.configure("Accent.TButton", font=("Helvetica", 10, "bold"))
    except Exception:
        pass

    app = cm.CarcinoMeterApp(root)

    splash_win.destroy()
    root.after(100, root.deiconify)
    root.mainloop()