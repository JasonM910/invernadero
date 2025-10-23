# Ejecuta este script para subir las lecturas del invernadero a Firebase Realtime Database.
# En la consola, ejecuta: python -m http.server -d public 8000
# Abre http://localhost:8000 en el navegador para ver el panel de monitoreo.

import argparse
import json
from pathlib import Path
from typing import Any, Dict, Iterable, Optional
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

try:
    import firebase_admin
    from firebase_admin import credentials, db
except ImportError:  # pragma: no cover - solo se usa cuando falta firebase_admin
    firebase_admin = None  # type: ignore[assignment]
    credentials = None  # type: ignore[assignment]
    db = None  # type: ignore[assignment]


REPO_ROOT = Path(__file__).resolve().parents[1]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Sube lecturas del invernadero a Firebase Realtime Database."
    )
    parser.add_argument(
        "--service-account",
        "-c",
        type=Path,
        help=(
            "Ruta al JSON de la cuenta de servicio. "
            "Si se omite, el script buscara uno disponible en el proyecto."
        ),
    )
    parser.add_argument(
        "--database-url",
        "-u",
        help="URL de la base de datos Realtime. Si se omite se intentara leer de --config.",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=REPO_ROOT / "public" / "firebase-config.json",
        help="Archivo JSON con la configuracion web de Firebase (para obtener apiKey y databaseURL).",
    )
    parser.add_argument(
        "--data",
        "-d",
        type=Path,
        default=REPO_ROOT / "data" / "sensors.json",
        help="Ruta al archivo JSON con la telemetria del invernadero.",
    )
    parser.add_argument(
        "--path",
        "-p",
        default="invernadero/telemetria",
        help="Nodo de destino en la base de datos Realtime.",
    )
    parser.add_argument(
        "--auth-token",
        help="Token para autenticar peticiones REST (ID token, database secret, etc.). Opcional.",
    )
    return parser.parse_args()


def load_payload(path: Path) -> Dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"No se encontro el archivo de datos: {path}")
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def ensure_firebase(service_account: Path, database_url: str) -> None:
    if firebase_admin is None:
        raise SystemExit(
            "La libreria firebase_admin no esta disponible. "
            "Instalala con: pip install firebase-admin"
        )
    if firebase_admin._apps:  # type: ignore[attr-defined]
        return
    cred = credentials.Certificate(service_account)
    firebase_admin.initialize_app(cred, {"databaseURL": database_url})


def push_to_firebase(target_path: str, payload: Dict[str, Any]) -> None:
    reference = db.reference(target_path)
    reference.set(payload)


def iter_candidate_paths(root: Path) -> Iterable[Path]:
    search_roots = [root / "scripts", root]
    patterns = (
        "*firebase-adminsdk*.json",
        "*service-account*.json",
        "serviceAccountKey.json",
    )
    seen = set()
    for base in search_roots:
        if not base.exists():
            continue
        for pattern in patterns:
            for candidate in base.glob(pattern):
                if candidate.is_file():
                    resolved = candidate.resolve()
                    if resolved not in seen:
                        seen.add(resolved)
                        yield resolved


def detect_service_account(explicit: Optional[Path]) -> Optional[Path]:
    if explicit:
        return explicit

    for candidate in iter_candidate_paths(REPO_ROOT):
        try:
            with candidate.open("r", encoding="utf-8") as handler:
                data = json.load(handler)
        except (OSError, json.JSONDecodeError):
            continue
        if data.get("type") == "service_account" and "private_key" in data:
            return candidate
    return None


def load_firebase_web_config(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {}
    try:
        with path.open("r", encoding="utf-8") as handler:
            return json.load(handler)
    except json.JSONDecodeError as exc:
        raise SystemExit(f"No se pudo interpretar {path}: {exc}") from exc


def resolve_database_url(explicit_url: Optional[str], config: Dict[str, Any]) -> str:
    url = explicit_url or config.get("databaseURL") or config.get("databaseUrl")
    if not url:
        raise SystemExit(
            "No se encontro la URL de la base de datos. "
            "Proporciona --database-url o agrega 'databaseURL' en el config."
        )
    return url


def push_via_rest(
    database_url: str,
    target_path: str,
    payload: Dict[str, Any],
    auth_token: Optional[str] = None,
) -> None:
    normalized_path = "/".join(part.strip("/") for part in target_path.split("/"))
    endpoint = f"{database_url.rstrip('/')}/{normalized_path}.json"

    params = {}
    if auth_token:
        params["auth"] = auth_token
    if params:
        endpoint = f"{endpoint}?{urlencode(params)}"

    request = Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="PUT",
    )
    try:
        with urlopen(request, timeout=15) as response:
            if response.status >= 300:
                raise SystemExit(
                    f"Firebase REST devolvio un estado inesperado: {response.status} {response.reason}"
                )
    except HTTPError as exc:
        body = exc.read().decode("utf-8", errors="ignore")
        raise SystemExit(
            f"Firebase REST devolvio HTTP {exc.code}: {body or exc.reason}"
        ) from exc
    except URLError as exc:
        raise SystemExit(f"No se pudo conectar a Firebase: {exc}") from exc


def main() -> None:
    args = parse_args()
    config = load_firebase_web_config(args.config)
    database_url = resolve_database_url(args.database_url, config)
    payload = load_payload(args.data)

    # Adjunta una marca de tiempo para facilitar la depuracion.
    payload.setdefault("sincronizadoEn", {}).update(
        {"python": Path(__file__).name}
    )

    service_account = detect_service_account(args.service_account)

    if service_account:
        if not service_account.exists():
            raise SystemExit(
                f"No se encontro el archivo de la cuenta de servicio: {service_account}"
            )
        ensure_firebase(service_account, database_url)
        push_to_firebase(args.path, payload)
        destino = database_url
        modo = "admin SDK"
    else:
        push_via_rest(
            database_url,
            args.path,
            payload,
            auth_token=args.auth_token,
        )
        destino = database_url
        modo = "REST"

    print(
        f"Datos sincronizados correctamente en '{args.path}' "
        f"({args.data} -> {destino}) usando {modo}."
    )


if __name__ == "__main__":
    main()
