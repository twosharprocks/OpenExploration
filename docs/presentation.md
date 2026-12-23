# From model to map and offline viewer

## Try it with Lantern Hall

1. Open **Project → Explore demo cave**. Try the bad survey shot, then restore the original and choose **Save demo project**.
2. Choose **HTML viewer**. Look down from Plan, switch Survey off and change Original colour to Elevation. The model has a deliberate gap. Reset brings back the starting view.
3. Choose **Design map**. Drag the letter B along the passage. Watch how the middle section changes where the surface is missing. Undo returns it to its original location.
4. Choose **Label** and click a rock on the plan. Enter a short name. Drag its dot to relocate it. Use **Remove** on a dot or letter to discard it.
5. Save the design and export the maps. Review the PDFs at A2 and inspect the scales. Section B should still show a break when it crosses the gap. Try reloading the design against the saved surface GLB. Confirm the demo uses metres, Z up and grid north along +Y.

## Your model

Open a supported PLY or CaveFlow GLB in **3D preview → Share & map**. Select a new local destination away from the project and sources. With a storage profile, save inside the configured output root. No cloud upload happens here.

**Save offline HTML** writes a self-contained file. Open it directly in a current desktop browser with JavaScript enabled. Drag to orbit, shift-drag to pan, scroll to zoom, or use the view controls. Try a two-finger gesture on touch screens. Cutaway hides geometry from the front of the view. It does not create a new surface. The CPU fallback may display a large mesh as points. A PLY without verified units is shown as unscaled. Survey linework works in the viewer. Sections require a mesh or point cloud. The demo combines its survey with the surface because both share a known frame.

The HTML contains the **whole loaded geometry**, including areas hidden in the preview, plus the public title, vertex colours and dimensions. Centre coordinates are removed. Camera records, file paths, EXIF and station names are omitted. Shape, scale and title can still reveal a sensitive location. Only share approved material. A standalone file can be copied or unpacked by its recipient. Large files can exhaust browser memory. Choose a smaller export when necessary.

## A2 proofs

The editor shows model-space placement. Check the finished PDFs for actual label positions, overlap and print readability. The preview profiles fit their panels independently. In the editor, vertical cuts hold X constant and look east, horizontal cuts hold Y constant and look north. Choose one to four cuts and up to twelve labels. Mesh sections intersect triangles. Cloud sections sample a band extending 6 cm on either side. Gaps are retained. The tool cannot infer whether absent measurements represent a real opening.

Choose **portrait** for colour and black-and-white sheets, or **landscape** for a single wide sheet. Branded layouts are also available to authorised users. Supply attribution and check the north reference. Only export metric sheets after verifying the axes and units against your survey. The switch records your decision for this export. It cannot transform or calibrate the model. Print at actual size and check the ruler. No survey grade is inferred. These are review documents only.

Keep **design.json** and **proof.json** private. They can contain local coordinates, author information and the geometry fingerprint. The design reopens only on the same coordinates, vertex order, colours and topology. A PLY and a converted GLB can differ. Keep the exact input. The proof records dimensions, sheet scales and mesh edges shared by one or more than two faces. These counts suggest areas to inspect. They do not certify coverage. An interrupted export may leave an incomplete folder. Use a new destination and check for the completed proof and all listed PDFs.

## Reproduce from source

Run from an installed environment. The recipe below is the saved design for that exact input. Choose new destinations for each run. The second command assumes you have independently checked the coordinate frame.

```sh
caveflow viewer model.glb tour.html --title "Example chamber"
caveflow design model.glb proofs --recipe design.json --metres-z-up-north
```

For multi-layer layouts with a site logo, imagery and inset registration, retain your existing map recipes and use the maps command.
