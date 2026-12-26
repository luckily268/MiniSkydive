import test from "node:test";
import assert from "node:assert/strict";
import { makeDriver } from "./pose.mjs";

test("whale uses paired synthetic strokes across the native layout", () => {
  const down = [], up = [];
  const send = makeDriver({
    onKeyDown: (vk, repeat, direct, synthetic) => { assert.equal(synthetic,true); down.push(vk); },
    onKeyUp: vk => up.push(vk)
  }, true);
  for (let i=0; i<7; i++) {
    send({version:1,left_key:true,right_key:true});
    send({version:1});
  }
  assert.deepEqual(down,up);
  assert.ok(new Set(down).size>2);
});

function driver() {
  const calls = [];
  const apply = makeDriver(new Proxy({}, {get: (_, name) => (...args) => calls.push([name, ...args])}));
  return {calls, send: pose => apply({version: 1, ...pose})};
}
test("Only synthetic keys, gaze in window units and one release per press", () => {
  const {calls, send} = driver();
  const pose = {state:"working", left_key:true, gaze:[-1,1], mouse_down:true, action:"right_click"};
  send(pose);
  send(pose);
  send({state:"done"});
  send({state:"done"});
  assert.deepEqual(calls.filter(([n]) => n !== "onWindowCursor"), [
    ["setThinkingMode",false], ["onKeyDown",70,false,false,true], ["onMouseDown","right"],
    ["setThinkingMode",false], ["triggerHappyDemo",2.8], ["onKeyUp",70], ["onMouseUp","right"]
  ]);
  assert.deepEqual(calls.filter(([n]) => n === "onWindowCursor"), [
    ["onWindowCursor",0,1,false], ["onWindowCursor",0,1,false], ["onWindowCursor",0.5,0.5,false]
  ]);
});
test("Unknown protocol is ignored and scrolling is edge-triggered", () => {
  const {calls, send} = driver();
  send({version:99, state:"error"});
  assert.equal(calls.length,0);
  send({state:"thinking"});
  const scroll = {state:"working", on_mouse:true, mouse_x:1, mouse_y:-1, action:"scroll", direction:-1};
  send(scroll);
  send(scroll);
  send({state:"error"});
  assert.equal(calls.filter(([n]) => n === "onMouseWheel").length,1);
  assert.deepEqual(calls[0],["setThinkingMode",true]);
  assert.deepEqual(calls[2],["onGlobalMouseMove",1,0]);
  assert.deepEqual(calls.at(-1),["triggerCrossDemo"]);
});
