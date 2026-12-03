import { app } from "../../scripts/app.js";

/**
 * ComfyUI caches a node by its own inputs plus every ancestor's inputs. One prompt per pass node feeding every
 * sampler therefore makes the first pass re-run when only the face style changes. Before queueing, replace each
 * used output with a MinesPassEncode node that gets only the fields of that pass. The saved workflow is unchanged.
 */
const PASSES = ["first_pass", "hires", "face", "hands"];
const STYLE_NUMBER = [null, "hires_style", "face_style", "hand_style"];
const isLink = value => Array.isArray(value) && value.length === 2 && typeof value[1] === "number";

/** The tag list only counts for a pass that drops tags, so editing it leaves the other passes cached. */
function withDrop(values) {
  const drop = values.drop === true && typeof values.drop_tags === "string" && values.drop_tags.trim() !== "";
  return isLink(values.drop) || isLink(values.drop_tags) ? values : { ...values, drop, drop_tags: drop ? values.drop_tags : "" };
}

/** The inputs of the MinesPassEncode node for one output, or null when it cannot be known before the run. */
function passInputs(classType, inputs, slot) {
  const values = rawPassInputs(classType, inputs, slot);
  return values && withDrop(values);
}

function rawPassInputs(classType, inputs, slot) {
  const negative = text => ({ clip: inputs.clip, quality: "", style: "", prompt: text, drop_tags: "", drop: false });
  if (classType === "MinesPromptPasses" && slot === 4) return negative(inputs.negative_prompt);
  if (classType === "MinesPromptNegative") {
    return { ...negative(inputs.negative_prompt), drop_tags: inputs.drop_tags, drop: inputs[`drop_${PASSES[slot]}`] };
  }
  const number = STYLE_NUMBER[slot] ? inputs[STYLE_NUMBER[slot]] : 1;
  if (isLink(number) || ![1, 2].includes(Number(number))) return null;
  return {
    clip: inputs.clip, quality: inputs.quality, style: inputs[`style_${Number(number)}`], prompt: inputs.prompt,
    drop_tags: inputs.drop_tags, drop: inputs[`drop_${PASSES[slot]}`],
  };
}

/** Rewrite an API prompt in place. Nodes it cannot split are left as they are. */
export function splitPromptPasses(output) {
  // A server that has not loaded MinesPassEncode yet (not restarted) gets the prompt as it is.
  if (!globalThis.LiteGraph?.registered_node_types?.MinesPassEncode) return output;
  const classes = ["MinesPromptPasses", "MinesPromptPositive", "MinesPromptNegative"];
  for (const [id, node] of Object.entries(output)) {
    if (!classes.includes(node?.class_type)) continue;
    const inputs = node.inputs ?? {};
    const consumers = [];
    for (const other of Object.values(output)) {
      for (const [name, value] of Object.entries(other?.inputs ?? {})) {
        if (isLink(value) && String(value[0]) === String(id)) consumers.push([other, name, value[1]]);
      }
    }
    const slots = [...new Set(consumers.map(([, , slot]) => slot))];
    const replacements = new Map(slots.map(slot => [slot, passInputs(node.class_type, inputs, slot)]));
    if ([...replacements.values()].some(value => !value)) continue;
    const newId = slot => `${id}_pass${slot}`;
    if (slots.some(slot => newId(slot) in output)) continue;

    for (const [other, name, slot] of consumers) other.inputs[name] = [newId(slot), 0];
    delete output[id];
    const title = node._meta?.title ?? "prompt";
    for (const [slot, passInputValues] of replacements) {
      output[newId(slot)] = { class_type: "MinesPassEncode", inputs: passInputValues, _meta: { title: `${title} (${slot})` } };
    }
  }
  return output;
}

app.registerExtension({
  name: "MinesPack.PromptPassesSplit",
  setup() {
    const graphToPrompt = app.graphToPrompt;
    app.graphToPrompt = async function (...args) {
      const result = await graphToPrompt.apply(this, args);
      try {
        if (result?.output) splitPromptPasses(result.output);
      } catch (error) {
        console.warn("[mine's pack] prompt per pass left unsplit:", error);
      }
      return result;
    };
  },
});
