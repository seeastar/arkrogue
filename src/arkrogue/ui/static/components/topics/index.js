import { rogue1Renderer } from "./rogue-1.js";
import { rogue2Renderer } from "./rogue-2.js";
import { rogue3Renderer } from "./rogue-3.js";
import { rogue4Renderer } from "./rogue-4.js";
import { rogue5Renderer } from "./rogue-5.js";
import { rogue6Renderer } from "./rogue-6.js";

const RENDERERS = {
  rogue_6: rogue6Renderer,
  rogue_5: rogue5Renderer,
  rogue_4: rogue4Renderer,
  rogue_3: rogue3Renderer,
  rogue_2: rogue2Renderer,
  rogue_1: rogue1Renderer,
};

export function getTopicRenderer(topicId) {
  return RENDERERS[topicId] || null;
}
