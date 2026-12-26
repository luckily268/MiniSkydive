// Input comes exclusively from MiniSkydive's animation scheduler.
export function makeDriver(engine, whale = false) {
  let previous = {};
  let button;
  // Animate only synthetic key positions. Never forward the user's typed text.
  const strikes = [
    ["left_key", whale ? [70, 68, 69, 65, 82] : [70]],
    ["right_key", whale ? [74, 75, 73, 76, 80] : [74]]
  ].map(([side, keys]) => ({side, keys, index: 0}));
  return function apply(pose) {
    if (pose.version !== 1) return;
    if (pose.state !== previous.state) {
      engine.setThinkingMode(pose.state === "thinking");
      if (pose.state === "done") engine.triggerHappyDemo(whale ? 2800 : 2.8);
      if (pose.state === "error") engine.triggerCrossDemo();
      if (pose.state === "waiting" || pose.state === "listening") engine.triggerCuriousDemo(whale ? 3000 : 3);
    }
    for (const strike of strikes) {
      const {side, keys, index} = strike;
      if (pose[side] && !previous[side]) engine.onKeyDown(keys[index], false, false, true);
      if (!pose[side] && previous[side]) {
        engine.onKeyUp(keys[index]);
        strike.index = (index + 1) % keys.length;
      }
    }
    if (pose.on_mouse) engine.onGlobalMouseMove((pose.mouse_x + 1) / 2, (pose.mouse_y + 1) / 2);
    if (pose.gaze || previous.gaze) {
      const [x, y] = pose.gaze ?? [0, 0];
      engine.onWindowCursor((x + 1) / 2, (y + 1) / 2, false);
    }
    const next = pose.mouse_down ? (pose.action === "right_click" ? "right" : "left") : undefined;
    if (next !== button) {
      if (button) engine.onMouseUp(button);
      if (next) engine.onMouseDown(next);
      button = next;
    }
    if (pose.action === "scroll" && previous.action !== "scroll") engine.onMouseWheel(pose.direction);
    previous = pose;
  };
}
