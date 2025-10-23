import { initializeApp } from "https://www.gstatic.com/firebasejs/9.22.2/firebase-app.js";
import {
  getDatabase,
  ref,
  onValue,
} from "https://www.gstatic.com/firebasejs/9.22.2/firebase-database.js";

const elements = {
  clock: document.getElementById("clock"),
  lastSync: document.getElementById("last-sync"),
  primaryReading: document.getElementById("primary-reading"),
  rawPayload: document.getElementById("raw-payload"),
};

const formatTime = (date) => {
  const hours24 = date.getHours();
  const hours12 = hours24 % 12 || 12;
  const minutes = String(date.getMinutes()).padStart(2, "0");
  const seconds = String(date.getSeconds()).padStart(2, "0");
  const period = hours24 >= 12 ? "p.m." : "a.m.";
  return `${String(hours12).padStart(2, "0")}:${minutes}:${seconds} ${period}`;
};

function startClock() {
  const updateClock = () => {
    elements.clock.textContent = formatTime(new Date());
  };
  updateClock();
  setInterval(updateClock, 1000);
}

async function loadFirebaseConfig() {
  try {
    const response = await fetch("firebase-config.json", { cache: "no-store" });
    if (!response.ok) {
      console.warn("[Firebase] No se encontro firebase-config.json. Usando datos locales.");
      return null;
    }
    const config = await response.json();
    if (!config?.projectId) {
      console.warn("[Firebase] Configuracion incompleta. Verifica firebase-config.json.");
      return null;
    }
    return config;
  } catch (error) {
    console.error("[Firebase] No se pudo leer firebase-config.json:", error);
    return null;
  }
}

function updateBoardFromFirebase(payload) {
  if (!payload) {
    elements.primaryReading.textContent = "Sin datos disponibles";
    elements.rawPayload.textContent = "Sin telemetria.";
    return;
  }

  const importantField =
    payload?.variables?.temperatura ??
    payload?.variables?.humedad ??
    payload?.ultimaLectura;

  if (importantField !== undefined) {
    const label = payload?.variables?.temperatura
      ? "Temperatura"
      : payload?.variables?.humedad
      ? "Humedad"
      : "Ultima lectura";
    elements.primaryReading.textContent = `${label}: ${importantField}`;
  } else {
    elements.primaryReading.textContent = "Datos recibidos";
  }

  elements.rawPayload.textContent = JSON.stringify(payload, null, 2);
  elements.lastSync.textContent = formatTime(new Date());
}

async function initFirebase() {
  const firebaseConfig = await loadFirebaseConfig();
  if (!firebaseConfig) {
    await hydrateFromLocalSample();
    return;
  }

  const app = initializeApp(firebaseConfig);
  const database = getDatabase(app);
  const greenhouseRef = ref(database, "invernadero/telemetria");

  onValue(
    greenhouseRef,
    (snapshot) => {
      updateBoardFromFirebase(snapshot.val());
    },
    (error) => {
      console.error("[Firebase] Error al leer la base de datos:", error);
      elements.primaryReading.textContent =
        "Error de conexion a Firebase (ver consola).";
    }
  );
}

async function hydrateFromLocalSample() {
  try {
    const response = await fetch("../data/sensors.json", { cache: "no-store" });
    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`);
    }
    const payload = await response.json();
    updateBoardFromFirebase(payload);
    console.info(
      "[Local] Mostrando datos de ejemplo de data/sensors.json. Configura Firebase para datos en vivo."
    );
  } catch (error) {
    console.warn("[Local] No se encontro data/sensors.json:", error);
    elements.primaryReading.textContent =
      "Configura Firebase o crea data/sensors.json.";
    elements.rawPayload.textContent =
      "Consulta la documentacion del proyecto para mas detalles.";
  }
}

function init() {
  startClock();
  initFirebase();
}

document.addEventListener("DOMContentLoaded", init);
