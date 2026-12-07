import { app } from "../../scripts/app.js";

// Settings (subgraph) nodes: multiline text fields with the prompt node's names keep its layout. Quality and the
// styles take one line, the negative prompt two, and the other multiline fields get the remaining height instead
// of sharing it equally.
const ONE_LINE = 48;
const TWO_LINES = 64;
const HEIGHTS = { quality: ONE_LINE, style: ONE_LINE, style_1: ONE_LINE, style_2: ONE_LINE, style_3: ONE_LINE, negative_prompt: TWO_LINES };
const styles = new Map(); // subgraph id -> <style>

function fixTextHeights(node) {
  if (!node.subgraph) return;
  const widgets = (node.widgets || []).filter(widget => widget.type !== "hidden" && !widget.hidden);
  const heightOf = widget => (widget.type === "customtext" ? HEIGHTS[widget.name] : undefined);
  if (!widgets.some(heightOf)) return;

  // Vue renderer: one grid row per widget, in widget order. The input panel inside the subgraph is excluded: it
  // renders each value as its own one-widget list, where these positional rules would hit every row.
  const SEL = `.lg-node-widgets:not([data-subgraph-io-panel] *):has([node-type="${node.type}"])`;
  const rows = [];
  let css = "";
  for (const [index, widget] of widgets.entries()) {
    const height = heightOf(widget);
    rows.push(height ? `${height}px` : widget.type === "customtext" ? "minmax(80px,1fr)" : "min-content");
    if (!height) {
      // Newer frontends are a flex column with inline heights: let the free fields absorb all spare room.
      if (widget.type === "customtext") {
        css += `
${SEL} > :nth-child(${index + 1}) { flex:1 1 0% !important; height:auto !important; min-height:80px !important; }
${SEL} > :nth-child(${index + 1}) [data-part="widget-textarea"] { height:100%; min-height:0 !important; }`;
      }
      continue;
    }

    // Legacy renderer.
    widget.options = widget.options || {};
    for (const key of ["getMinHeight", "getMaxHeight", "getHeight"]) widget.options[key] = () => height;

    const CHILD = `${SEL} > :nth-child(${index + 1})`;
    const oneLine = height === ONE_LINE;
    css += `
${CHILD} { height:${height}px !important; min-height:0 !important; max-height:${height}px; }
${CHILD} textarea {
  height:${height}px !important; min-height:${height}px !important; max-height:${height}px !important;
  box-sizing:border-box; padding-top:20px; padding-bottom:${oneLine ? 8 : 12}px; line-height:16px; resize:none;
  white-space:${oneLine ? "pre" : "pre-wrap"}; overflow-x:hidden !important;
  overflow-y:${oneLine ? "hidden" : "auto"} !important;
}
/* Newer frontends put the label in a 24px header above the textarea and give the box a minimum height. */
${CHILD} [data-part="widget-textarea"] { height:${height}px; min-height:0 !important; }
${CHILD} [data-part="widget-textarea"] textarea {
  height:auto !important; min-height:0 !important; max-height:none !important;
  padding-top:0; padding-bottom:${oneLine ? 6 : 8}px;
}`;
  }
  let style = styles.get(node.type);
  if (!style) {
    style = document.createElement("style");
    document.head.appendChild(style);
    styles.set(node.type, style);
  }
  style.textContent = `${SEL} { grid-template-rows: ${rows.join(" ")} !important; }${css}\n`;
}

app.registerExtension({
  name: "MinesPack.SettingsLayout",
  nodeCreated(node) {
    // A subgraph node gets its widgets after creation.
    queueMicrotask(() => fixTextHeights(node));
  },
  loadedGraphNode(node) {
    fixTextHeights(node);
  },
});
