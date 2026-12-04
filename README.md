# Pallets
A Python desktop application for designing wooden pallets, previewing them in 3D, and exporting drawings and CAD models. (vibecoded)

# Features

- Pallet Layout Calculation: Computes exact positions and spacing for top boards, longitudinal stringers, bottom crossbars, optional IPPC heat-treatment notes, lower skids, side beams, and edge offsets.

- Live 3D Preview: Renders an isometric 3D preview right inside the GUI.
  
  ![description](preview/preview_pallet01.png)
  ![description](preview/preview_pallet02.png)

- Multi-Page PDF Drawings: Generates a 3-page PDF combining a vector 3D view (ReportLab) with top, side, and front orthographic views, dimensions, and a summary table (Matplotlib + pypdf).
  
  ![description](preview/pallet_1500x3000mm_1.png)
  ![description](preview/pallet_1500x3000mm_2.png)
  ![description](preview/pallet_1500x3000mm_3.png)

- STEP (.stp) Assembly Export: Exports each individual timber piece as a named part inside a CadQuery assembly (cq.Assembly) for use in CAD software.

- XML Presets: Saves and loads named pallet configurations in a local XML file.