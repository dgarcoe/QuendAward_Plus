# Contact map and activity reports

Open **QSO log → Statistics** for the selected callsign. Filters apply to the charts and image exports. The displayed period runs from the first to the last matching QSO date in UTC. Counts include duplicates unless you filter them out.

## Final activity report

Clear all filters and select **Informe final de actividad · PDF**. This creates a landscape A4 snapshot of the full log. It does not close the activity. For the final publication, wait until operators finish their reservations and all logs have been imported. Reload the page before downloading.

The first page separates valid and duplicate contacts. Activation time and operator counts cover completed reservations only. The charts include all logged contacts, with daily and cumulative totals, bands, modes, UTC hours, the world map and a paginated DXCC breakdown. The report uses rendered images and contains no operator ranking. Its UTC generation timestamp comes from the browser clock.

## Image exports

- **Panel de QSOs · PNG** combines the summary, main charts and world map. Large dashboards are scaled down to limit memory use.
- **Gráfica actual · PNG** preserves the map zoom, position and visible layers.
- **Resumen · PNG** exports the summary cards.
- **Todas las imágenes · ZIP** contains the summary and each chart separately. The ZIP, dashboard and PDF always show the worldwide view with both location layers.

The separate activation statistics page exports completed reservations. Its ZIP includes time by operator. Review callsigns before publishing images.

## Map controls and accuracy

Toggle the blue and yellow layers independently. Blue marks the centre of a valid 4, 6, 8 or 10 character Maidenhead locator from GRIDSQUARE. Yellow marks an estimated DXCC reference position inferred from the callsign. It can be far from the actual station. Unlocated contacts are counted separately.

Larger circles represent more contacts. Legend totals cover the selection across all zoom levels. Use + and − or Shift and the mouse wheel to zoom, drag to pan, and tap or hover over a point for details. **Vista mundial** resets the camera.

The browser draws the map locally without sending QSOs to mapping services. It uses Natural Earth at 1:110 million via world-atlas 2.0.2 and the logbook's bigcty coordinates (coordination/cty-license.txt). ZIP generation uses fflate 0.8.4. Licenses for world-atlas and fflate are in static/vendor. The logbook charts and full report require Plotly to load from its CDN.
