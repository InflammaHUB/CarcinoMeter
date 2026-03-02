<div align="center">
<img src="assets/carcinometer_logo.png" alt="CarcinoMeter Logo" width="300">

# **CarcinoMeter**

**An Open-Source Image Analysis Tool for Organoid and Spheroid Quantification**
</div>
<br>

## **🔬 Overview**

**CarcinoMeter** is a Python-based software developed at the Laboratório de Inflamação (IBCCF/UFRJ) designed to automate the morphological quantification of 3D cell cultures, such as organoids and spheroids.

By eliminating inter-observer bias and reducing manual labor, CarcinoMeter provides a high-throughput, reproducible pipeline for extracting key metrics like Area, Diameter, Perimeter, Convex Hull, Circularity, and Aspect Ratio directly from microscopy images.
<br>
<br>
## **⚙️ Key Features**

* **🖥️ User-Friendly GUI:** No coding experience required. Operates through an intuitive Graphical User Interface.  
* **⏱️ Automated Batch Processing:** Process entire folders of images in seconds.  
* **🧫 Dual Mode Analysis:** Supports both **Brightfield** (dark objects on light backgrounds) and **Fluorescence** (bright objects on dark backgrounds) microscopy.  
* **📏 Built-in Calibration Tool:** Easily calculate the mm/pixel conversion factor using a reference image (e.g., Neubauer chamber).  
* **📊 Standardized Exports:** Automatically aggregates all data into a clean, ready-to-analyze CSV file (supporting both USA and BRA decimal formats).
<br>

## **📊 Interface & Outputs**

### **1\. The Graphical User Interface (GUI)**

This software is designed to be straightforward. Users can load folders, adjust settings, and track batch processing progress in real-time. For more detailed information, please read the manual by clicking the Help button at any time.

<div align="center">
<img src="assets/carcinometer_screenshot.png" alt="CarcinoMeter GUI" width="700">
</div>

### **2\. Built-in Calibration Tool**

To ensure accurate real-world measurements, CarcinoMeter features a built-in calibration window. Users can load a reference image (like a 1mm micrometer or a Neubauer chamber) taken with the same microscope settings, draw a line over the known distance, and automatically generate the correct Conversion Factor.

<div align="center">
<img src="assets/carcinometer_calibration_screenshot.png" alt="Calibration Tool" width="700">
</div>

### **3\. Automated Morphological Detection**

For every image processed, CarcinoMeter generates a \_quantified.png output. Below are examples of how the algorithm adapts to both perfectly round spheroids and irregular organoids:

<div align="center">
<img src="assets/test_sample_2_quantified.png" alt="Quantified Output - Round Spheroid" width="400">
<img src="assets/test_sample_1_quantified.png" alt="Quantified Output - Irregular Organoid" width="400">
<p><em>Left: Detection of a highly circular spheroid. Right: Contour demarcation of an irregular organoid.</em></p>
</div>

### **4\. Processing Details**

The software also exports a \_detail.png file, allowing researchers to inspect the exact thresholding mask and contour validation applied by the algorithm.

<div align="center">
<img src="assets/test_sample_2_detail.png" alt="Processing Details - Round" width="400">
<img src="assets/test_sample_1_detail.png" alt="Processing Details - Irregular" width="400">
</div>

### **5\. Manual Processing Mode**

For images with poor contrast or extensive debris where automatic batch processing fails, CarcinoMeter includes a dedicated **Manual Mode**. Users can select specific images, adjust brightness and contrast thresholds in real-time to isolate the organoid, and measure it individually.

<div align="center">
<img src="assets/carcinometer_manual_screenshot.png" alt="Manual Processing Mode" width="700">
</div>


<br>

## **💻 Installation & Usage**

### **Option A: Ready-to-Use Executable**

You do not need to install Python to use CarcinoMeter on Windows.

1. Go to the **Releases** page of the right side of this repository.  
2. Download the latest `CarcinoMeter_vX.X.exe` file.  
3. Double-click the downloaded .exe file to run the program immediately.

**Note:** As an independent scientific software, Windows Defender might show a "SmartScreen" warning. Click **"More info" \> "Run anyway"**.

### **Option B: Run from Source**

If you are using macOS/Linux or want to modify the code:

1. Clone this repository:  
<pre>
   git clone https://github.com/InflammaHUB/CarcinoMeter.git
</pre>
3. Navigate to the folder and install the dependencies:  
<pre>
   cd CarcinoMeter  
   pip install -r requirements.txt
</pre>
5. Run the script:  
<pre>
   python CarcinoMeter_v1.py
</pre>
<br>

## **🧪 Test Datasets**

To help you get familiar with the software, this repository includes two folders with sample data:

* `📂 test_calibration`: Contains an image of a Neubauer chamber. The distance between the vertices (edges) of the large square corresponds exactly to **1 mm**. Use this with the "Generate Factor" button to learn how to calibrate the software.  
* `📂 test_samples`: Contains raw brightfield images of spheroids. Load this folder into the software to test the batch processing.
<br>

## **📚 Citation**

If you use CarcinoMeter in your research, please cite our paper:

**\[Authors\]** (202X). **\[Title of paper\]**. *\[Journal Name\]*. DOI: \[Link to DOI\]
<br>
<br>

## **⚖️ License & Contact**

This project is licensed under the **GNU General Public License v3.0 (GPL-3.0)** \- see the LICENSE file for details. It ensures that the software remains free and open-source for the scientific community.

* **Developed by:** [Beatriz Carvalho](mailto:beacarvalho@biof.ufrj.br)
* **Institution:** [Laboratório de Inflamação, IBCCF \- Universidade Federal do Rio de Janeiro (UFRJ)](https://www.instagram.com/inflamma_lab)  
* **Contact:** labinflamacao@biof.ufrj.br
