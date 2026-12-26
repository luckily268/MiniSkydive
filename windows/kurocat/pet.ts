import { KuroCatEngine3D } from "./src/catEngine3d";
import { KuroCatEngine } from "./src/catEngine";
import { BUILTIN_WEB_CATS } from "./src/builtinCats";
import { makeDriver } from "./pose.mjs";

const send = (kind: string) => window.__TAURI__.core.invoke("pet_event", { kind });
const canvas = document.querySelector<HTMLCanvasElement>("#cat")!;
async function start() {
  const [id, layout] = await window.__TAURI__.core.invoke("appearance");
  const skin = BUILTIN_WEB_CATS.find(item => item.id === id);
  if (!skin || !["65", "98", "108", "macbook"].includes(layout)) throw Error("Unknown appearance");
  // Choose the canvas context before creating either renderer. The native 2D
  // engine routes keyboard geometry to DaFeiYuRenderer, including tail taps.
  const engine = id === "dafeiyu"
    ? new KuroCatEngine(canvas)
    : new KuroCatEngine3D(canvas, { embedded: false, maxDprCap: 1.5 });
  if (engine instanceof KuroCatEngine) {
    engine.setCatAppearance(id, skin);
    engine.setTailKeyConfig("smart", []);
  } else {
    engine.setCatSkin(skin);
  }
  engine.setKeyboardConfig(layout, "cat", false);
  engine.setHeadphones(false);
  engine.setEyeGazeMode("window");
  engine.setPurrAllowed(false);
  engine.setFpsCap(30);
  engine.showKeyBubbles = false;
  window.petPose = makeDriver(engine, id === "dafeiyu");

  let press: PointerEvent | undefined;
  canvas.onpointerdown = e => {
    if (e.button === 0) {
      press = e;
      canvas.setPointerCapture(e.pointerId);
    }
  };
  canvas.onpointermove = e => {
    if (press && Math.hypot(e.screenX - press.screenX, e.screenY - press.screenY) > 4) {
      press = undefined;
      canvas.releasePointerCapture(e.pointerId);
      void send("drag");
    }
  };
  canvas.onpointerup = e => {
    if (press && e.button === 0) void send("click");
    press = undefined;
  };
  canvas.onpointercancel = () => { press = undefined; };
  canvas.oncontextmenu = e => { e.preventDefault(); void send("menu"); };
  canvas.addEventListener("webglcontextlost", () => void send("failed"));
  window.addEventListener("resize", () => engine.resize());
  engine.resize();
  // A hidden WebView2 may suspend animation frames. Draw synchronously before showing.
  if (engine instanceof KuroCatEngine3D) {
    engine.renderSnapshot();
    if (engine.isContextLost()) throw Error("WebGL unavailable");
  }
  engine.start();
  await send("ready");
}
start().catch(() => void send("failed"));
