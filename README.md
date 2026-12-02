<div align="center">
<img src="assets/carcinometer_logo.png" alt="CarcinoMeter Logo" width="300">

# **CarcinoMeter**

**An Open-Source Image Analysis Tool for Organoid and Spheroid Quantification**
</div>
<br>

## **🔬 Overview**

**CarcinoMeter** is an open-source Python software developed at the Laboratório de Inflamação (IBCCF/UFRJ) designed to automate the morphological quantification and statistical bioanalysis of 3D cell cultures, such as organoids and spheroids.

By eliminating inter-observer bias and reducing manual labor, CarcinoMeter provides a high-throughput, reproducible pipeline for extracting key morphometric metrics (Area, Diameter, Perimeter, Smooth Perimeter, Roughness, Circularity, and Aspect Ratio) directly from microscopy images. Furthermore, it incorporates statistical bioanalysis (PC1, PC2 and PCA) and temporal kinetics matrix compilation.
<br>
<br>

## **⚙️ Key Features**

* **🖥️ User-Friendly GUI:** No coding experience required. Operates through an intuitive Graphical User Interface.  
* **⏱️ Automated Batch Processing:** Process entire folders of images in seconds with multithreaded execution.  
* **🧫 Multi-Mode Analysis:** Supports **Isolated Spheroids** (one per image), **Spheroid Scanning** (multiple per image), and **Statistical Bioanalysis** (PCA & Kinetics).  
* **📏 Automated & Interactive Calibration:** Calculate the mm/pixel conversion factor using stage micrometers with automated line detection and zoom-in manual correction.  
* **📊 Multivariate Statistical Bioanalysis:** Automated dataset consolidation, metadata mapping (Treatment & Time), dimensionality reduction (PCA), trajectory kinetics, confidence ellipses, and hierarchical clustermaps (Heatmaps).  
* **🖼️ Interactive Kinetics Image Matrix:** Build temporal grid figures with real-time magnification adjustments, treatment reordering, custom color-coded indicators, and dynamic zoom-compensated scale bars.  
* **🔒 Cryptographic Data Integrity:** Built-in SHA-256 digital seals embedded across all generated CSVs, plots, and image metadata to prevent scientific data tampering.
<br>

## **📊 Interface & Core Outputs**

### **1. The Graphical User Interface (GUI)**

Designed to be straightforward and accessible. Users can select operational modes, load folders, configure calibration factors, and monitor batch processing in real-time. Detailed documentation is accessible anytime via the **Help** button.

<div align="center">
<img src="assets/carcinometer_screenshot.png" alt="CarcinoMeter GUI" width="700">
</div>

### **2. Built-in Calibration Tool**

To ensure accurate real-world millimeter ($mm$) measurements, CarcinoMeter features a dedicated calibration window. Users can load a stage ruler or hemocytometer photo taken under the same optical conditions. The software automatically scans for horizontal scale bars or allows manual drag-and-drop measurement with zoom support.

<div align="center">
<img src="assets/carcinometer_calibration_screenshot.png" alt="Calibration Tool" width="700">
</div>

### **3. Automated Morphological Detection**

For every quantified image, CarcinoMeter exports an annotated validation file (`..._quantified.png`):

<div align="center">
<img src="assets/test_sample_2_quantified.png" alt="Quantified Output - Round Spheroid" width="400">
<img src="assets/test_sample_1_quantified.png" alt="Quantified Output - Irregular Organoid" width="400">
<p><em>Left: Detection of a regular spherical organoid. Right: Contour boundary extraction of an irregular, invasive spheroid.</em></p>
</div>

### **4. Processing Validation Details**

The software exports a 3-panel diagnostic image (`..._detail.png`) displaying the raw source image, the binary threshold mask (Otsu segmentation), and the extracted morphological contours for fast quality control.

<div align="center">
<img src="assets/test_sample_2_detail.png" alt="Processing Details - Round" width="400">
<img src="assets/test_sample_1_detail.png" alt="Processing Details - Irregular" width="400">
</div>

### **5. Manual Processing Mode**

For challenging images with low optical contrast, debris, or illumination artifacts where automated thresholding is suboptimal, **Manual Mode** enables single-image inspection with real-time brightness and contrast sliders.

<div align="center">
<img src="assets/carcinometer_manual_screenshot.png" alt="Manual Processing Mode" width="700">
</div>

<br>

## **📈 Statistical Bioanalysis & Kinetics Pipeline**

The **Statistical Bioanalysis (PCA & Kinetics)** module enables multi-dataset analysis, linking morphological profiling with morphological profiling and image grid assembly.

<div align="center">
<img src="assets/carcinometer_bioanalysis_dashboard_screenshot.png" alt="Bioanalysis Dashboard" width="750">
<p><em>Statistical Bioanalysis Dashboard: dataset configuration, PCA execution, plot customizations, and kinetics matrix assembly.</em></p>
</div>

---

### **Step 1: Dataset Loading & Metadata Mapping**
Load multiple CarcinoMeter CSV output files simultaneously. The built-in auditor validates cryptographic signatures on input spreadsheets. Using the interactive table, assign experimental variables (**Treatment** and **Time**) in batch:

<div align="center">
<img src="assets/carcinometer_metadata_mapping_screenshot.png" alt="Metadata Assignment Window" width="700">
</div>

---

### **Step 2: Feature Selection & PCA Modeling**
Select specific morphometric dimensions (Area, Perimeter, Circularity, Roughness, Aspect Ratio) and designate an optional baseline reference control group (anchoring kinetics at $T_0 = 0.0$). The pipeline automatically computes standardization Z-scores, eigenvalues, principal component coordinates (PC1 & PC2), and variable feature contributions.

<div align="center">
<img src="assets/carcinometer_pca_feature_selection_screenshot.png" alt="Feature Selection and Control Baseline" width="450">
</div>

---

### **Step 3: Interactive Plot Customization**
Customize and export publication-ready 300 DPI figures using the built-in Plot Editor. Modify chart titles, axis labels, numerical limits, font sizes, custom treatment colors, and legend ordering in real-time:

<div align="center">
<img src="assets/carcinometer_plot_editor_screenshot.png" alt="Plot Editor Customization" width="750">
</div>

#### **Bioanalysis Graphical Outputs:**

* **PCA Trajectory Map (`PCA_Trajectory_Map.png`):** Maps multivariate morphological paths over time with centroid kinetics vectors and timepoint labels.
<div align="center">
<img src="assets/carcinometer_PCA_Trajectory_Map.png" alt="PCA Trajectory Map" width="480">
<p><em>Negative PC1 (left) groups are cohesive, highly circular spheroids (4T1 and 67NR) displaying stable phenotypes across days. In contrast, positive PC1 (right) separates larger, rougher spheroids, with LoVo progressively toward the upper-right quadrant (increasing area, roughness, and elongation from D3 to D7), while B16F1 remains within the positive PC1 domain with an irregular border.</em></p>
</div>

* **PCA Confidence Ellipses (`PCA_Confidence_Ellipses.png`):** 95% confidence intervals biplot with directional feature loading vectors indicating morphological drivers.
<div align="center">
<img src="assets/carcinometer_PCA_Confidence_Ellipses.png" alt="PCA Confidence Ellipse" width="480">
<p><em>The vector biplot reveals the primary drivers of segregation: Circularity points leftward, anchoring compact 4T1 and 67NR spheroids in tight confidence ellipses. Area and Roughness drive samples toward the right (LoVo and B16F1), while the upward Aspect Ratio vector separates elongated LoVo organoids (top) from flatter, non-elongated B16F1 aggregates (bottom).</em></p>
</div>

* **Hierarchical ClusterMap (`PCA_Hierarchical_Heatmap.png`):** Standardized Z-score heatmap with full sorting.
<div align="center">
<img src="assets/carcinometer_PCA_Hierarchical_Heatmap.png" alt="Hierarchical Heatmap" width="480">
<p><em>Unsupervised dendrograms separate samples into two primary morphometric branches: a cohesive cluster (top: 4T1 and 67NR) characterized by elevated Circularity (red) and low Area/Roughness (blue), versus an expansive cluster (bottom: LoVo and B16F1) exhibiting prominent Area, Perimeter, and Roughness signatures.</em></p>
</div>

* **PCA Feature Loadings (`PCA_Loadings_Plot.png`):** Bar charts showing feature weights and contributions to PC1 and PC2.
<div align="center">
<img src="assets/carcinometer_PCA_Loadings_Plot.png" alt="PCA Loadings Plot" width="480">
<p><em>PC1 is the primary axis of size and boundary complexity (positive Perimeter, Roughness, and Area vs. negative Circularity), distinguishing compact spheroids from disaggregated structures. PC2 functions as the elongation axis, dominated by Aspect Ratio, isolating elongated organoid morphologies from rounded or amorphous profiles.</em></p>
</div>


---

### **Step 4: Interactive Kinetics Image Matrix**
Build high-resolution temporal grid figures comparing treatment conditions across timepoints:

* **Selection Modes:** Choose spheroids representing the statistical **Median PC1** score or pick individual images using **Free Manual Choice**.
* **Interactive Adjustments:** Real-time global zoom magnification, click-and-drag ROI recentering, and per-cell brightness/contrast tuning.
* **Visual Formatting:** Drag-and-drop treatment reordering (Up/Down), customizable color-coded vertical indicator bars, and zoom-calibrated scale bars ($\mu\text{m}$, $\text{mm}$, or $\text{px}$).

<div align="center">
<img src="assets/carcinometer_matrix_editor_screenshot.png" alt="Interactive Matrix Customizer" width="750">
<br>
<img src="assets/carcinometer_Morphological_Kinetics_Matrix_Sample.png" alt="High-Resolution Kinetics Grid Output" width="700">
<p><em>Exported Kinetics Image Matrix accompanied by an automated structured audit log file.</em></p>
</div>

<br>

## **🔒 Cryptography & Data Integrity Auditing**

CarcinoMeter features an integrated **Data Integrity Auditor** to guarantee reproducibility and prevent post-analysis tampering:

* **Pixel & Metadata Seals:** Every output image receives an invisible SHA-256 cryptographic seal (`DigitalSeal`) computed directly from raw pixel bytes.
* **Spreadsheet Validation:** Exported CSV reports embed SHA-256 checksums matching measurement tables.
* **Auditing Tool:** Click the **Audit** button in the main menu to audit any CSV or output image folder. The software detects modified pixels or altered numerical values instantly.

<div align="center">
<img src="assets/carcinometer_audit_screenshot.png" alt="Cryptographic Auditor Report" width="600">
</div>

<br>

## **💻 Installation & Usage**

### **Option A: Direct Downloads (Recommended)**
You **do not need to install Python** or any dependencies to use CarcinoMeter. We provide ready-to-use binaries for major operating systems.

[![Build Status](https://github.com/InflammaHUB/CarcinoMeter/actions/workflows/build.yml/badge.svg)](https://github.com/InflammaHUB/CarcinoMeter/actions)<br>
**[🚀 Click here to download the latest version for your system](https://github.com/InflammaHUB/CarcinoMeter/releases/latest)**

| Operating System | Download File | Installation Note |
| :--- | :--- | :--- |
| **Windows** | `CarcinoMeter_Windows.exe` | Single executable. No installation required. |
| **macOS** | `CarcinoMeter_MacOS.zip` | Portable `.app` bundle. |
| **Linux** | `CarcinoMeter_Linux.bin` | Standalone binary for Ubuntu/Debian. |

---

#### **🖥️ Windows Instructions**
1. Download `CarcinoMeter_Windows.exe`.
2. Double-click to run.
3. **Security Note:** Windows might show a "SmartScreen" warning. Click **More info** → **Run anyway**.

#### **🍎 macOS Instructions**
1. Download `CarcinoMeter_MacOS.zip` and extract it.
2. **First Run:** To bypass security blocks, **Right-Click** the `CarcinoMeter_v1.app` and select **Open**. 
3. Confirm by clicking **Open** again in the popup dialog.

#### **🐧 Linux Instructions**
1. Download `CarcinoMeter_Linux.bin`.
2. Open your terminal and give it execution permissions:
`chmod +x CarcinoMeter_Linux.bin`
3. Run the application:
`./CarcinoMeter_Linux.bin`<br>
<br>

### **Option B: Run from Source**
If you want to modify the code or contribute to the project:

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

## **🎬 Video Tutorials**

### **Tutorial 01: Spheroid Image Processing & Segmentation**
[assets/carcinometer_tutorial01.mp4](https://github.com/InflammaHUB/CarcinoMeter/raw/refs/heads/main/assets/carcinometer_tutorial01.mp4)
<br>
### **Tutorial 02: Statistical Bioanalysis (PCA & Kinetics)**
[assets/carcinometer_tutorial02.mp4](https://github.com/InflammaHUB/CarcinoMeter/raw/refs/heads/main/assets/carcinometer_tutorial02.mp4)
<br>
### **Tutorial 03: Interactive Chart & Figure Customization**
[assets/carcinometer_tutorial03.mp4](https://github.com/InflammaHUB/CarcinoMeter/raw/refs/heads/main/assets/carcinometer_tutorial03.mp4)
<br>
### **Tutorial 04: Automated & Custom Morphology Matrices**
[assets/carcinometer_tutorial04.mp4](https://github.com/InflammaHUB/CarcinoMeter/raw/refs/heads/main/assets/carcinometer_tutorial04.mp4)
<br>
<br>

## **📚 Citation**

If you use CarcinoMeter in your research, please cite our paper:

**\[Authors\]** (202X). **\[Title of paper\]**. *\[Journal Name\]*. DOI: \[Link to DOI\]
<br>
<br>

## **⚖️ License & Contact**

This project is licensed under the **GNU General Public License v3.0 (GPL-3.0)** \- see the LICENSE file for details. It ensures that the software remains free and open-source for the scientific community.
<br>
<br>
**Copyright (C) 2026 Universidade Federal do Rio de Janeiro (UFRJ)**<br>
**Authors:** Beatriz Carvalho de Lima; Bruno Lourenço Diaz; Miriam Bianchi de
Frontin Werneck; Fernanda Neves da Cunha; Glenda Domingos Mascarenhas;
Leonardo Senna Muniz; Maria Eduarda Fernandes Galdino.<br>
INPI Computer Program Registration No.: BR512026010380-0<br>
Date of Creation: 06/07/2026<br>

* **Developed by:** [Beatriz Carvalho](mailto:beacarvalho@biof.ufrj.br)
* **Institution:** [Laboratório de Inflamação, IBCCF \- Universidade Federal do Rio de Janeiro (UFRJ)](https://github.com/inflammalab)  
* **Contact:** labinflamacao@biof.ufrj.br
