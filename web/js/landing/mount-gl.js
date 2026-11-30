import * as THREE from "../../vendor/three.module.js";

if (window.NOCTURNE && typeof window.NOCTURNE.mountGL === "function") {
  window.NOCTURNE.mountGL(THREE);
}
