import { createContext, type ReactNode, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { api, type ApiError, type Models, type Queue, type Recording, type Settings, type SystemInfo, uploadFile } from "./api";
import { useApi } from "./hooks";

export interface UploadItem {
  key: number;
  file: File;
  /** Length read by the browser before the upload; the server measures it exactly. */
  duration: number | null;
  progress: number;
  status: "waiting" | "uploading" | "checking" | "uploaded" | "error";
  error: string | null;
  recording: Recording | null;
  abort?: () => void;
}

interface AppState {
  settings: Settings;
  saveSettings: (changes: Partial<Settings>) => Promise<void>;
  system: SystemInfo | null;
  reloadSystem: () => Promise<void>;
  models: Models | null;
  reloadModels: () => Promise<void>;
  queue: Queue | null;
  reloadQueue: () => Promise<void>;
  uploads: UploadItem[];
  addFiles: (files: File[]) => void;
  removeUpload: (key: number) => void;
  clearUploads: (recordingIds: string[]) => void;
}

const Context = createContext<AppState | null>(null);

export function useApp(): AppState {
  const value = useContext(Context);
  if (!value) throw new Error("AppProvider is missing");
  return value;
}

const PARALLEL_UPLOADS = 2;

function readDuration(file: File): Promise<number | null> {
  return new Promise((resolve) => {
    const audio = new Audio();
    const url = URL.createObjectURL(file);
    const finish = (value: number | null) => {
      URL.revokeObjectURL(url);
      audio.removeAttribute("src");
      resolve(value);
    };
    audio.preload = "metadata";
    audio.onloadedmetadata = () => finish(Number.isFinite(audio.duration) ? audio.duration : null);
    audio.onerror = () => finish(null);
    audio.src = url;
  });
}

export function AppProvider({ children, fallback }: { children: ReactNode; fallback: (error: ApiError | null, retry: () => void) => ReactNode }) {
  const settings = useApi<Settings>("/settings");
  const system = useApi<SystemInfo>("/system");
  const models = useApi<Models>("/models", (data) =>
    data?.models.some((m) => m.download?.status === "downloading" || m.download?.status === "installing") ? 1000 : 30_000,
  );
  const queue = useApi<Queue>("/queue", (data) => (data && (data.items.length || data.preparing.length) ? 1500 : 6000));

  const [uploads, setUploads] = useState<UploadItem[]>([]);
  const uploadsRef = useRef(uploads);
  uploadsRef.current = uploads;
  const nextKey = useRef(1);

  const patch = useCallback((key: number, change: Partial<UploadItem>) => {
    setUploads((list) => list.map((item) => (item.key === key ? { ...item, ...change } : item)));
  }, []);

  const addFiles = useCallback(
    (files: File[]) => {
      const limit = (settings.data?.max_upload_mb ?? 2048) * 1024 ** 2;
      const allowed = system.data?.extensions ?? [];
      const items = files.map<UploadItem>((file) => {
        const extension = file.name.includes(".") ? `.${file.name.split(".").pop()!.toLowerCase()}` : "";
        let error: string | null = null;
        if (allowed.length && !allowed.includes(extension)) error = "Bu format dəstəklənmir.";
        else if (file.size === 0) error = "Fayl boşdur.";
        else if (file.size > limit) error = `Fayl ${settings.data?.max_upload_mb} MB limitindən böyükdür. Limiti Parametrlərdə dəyişmək olar.`;
        return { key: nextKey.current++, file, duration: null, progress: 0, status: error ? "error" : "waiting", error, recording: null };
      });
      setUploads((list) => [...list, ...items]);
      for (const item of items) {
        if (!item.error) void readDuration(item.file).then((duration) => duration && patch(item.key, { duration }));
      }
    },
    [settings.data, system.data, patch],
  );

  const reloadQueue = queue.reload;
  useEffect(() => {
    const running = uploads.filter((u) => u.status === "uploading" || u.status === "checking").length;
    for (const item of uploads.filter((u) => u.status === "waiting").slice(0, PARALLEL_UPLOADS - running)) {
      const upload = uploadFile(item.file, (share) => patch(item.key, share >= 1 ? { progress: 1, status: "checking" } : { progress: share }));
      patch(item.key, { status: "uploading", abort: upload.abort });
      upload.promise.then(
        (recording) => {
          patch(item.key, { status: "uploaded", progress: 1, recording, duration: recording.duration || item.duration });
          void reloadQueue();
        },
        (error: ApiError) => {
          if (error.status !== -1) patch(item.key, { status: "error", error: error.message });
        },
      );
    }
  }, [uploads, patch, reloadQueue]);

  // Closing the page would interrupt a running upload.
  const uploading = uploads.some((u) => u.status === "waiting" || u.status === "uploading" || u.status === "checking");
  useEffect(() => {
    if (!uploading) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [uploading]);

  const removeUpload = useCallback((key: number) => {
    uploadsRef.current.find((u) => u.key === key)?.abort?.();
    setUploads((list) => list.filter((u) => u.key !== key));
  }, []);

  const clearUploads = useCallback((ids: string[]) => {
    setUploads((list) => list.filter((u) => !u.recording || !ids.includes(u.recording.id)));
  }, []);

  const setSettings = settings.setData;
  const saveSettings = useCallback(
    async (changes: Partial<Settings>) => {
      const saved = await api<Settings>("/settings", { method: "PUT", body: changes });
      setSettings(() => saved);
    },
    [setSettings],
  );

  const value = useMemo<AppState | null>(
    () =>
      settings.data && {
        settings: settings.data,
        saveSettings,
        system: system.data,
        reloadSystem: system.reload,
        models: models.data,
        reloadModels: models.reload,
        queue: queue.data,
        reloadQueue,
        uploads,
        addFiles,
        removeUpload,
        clearUploads,
      },
    [settings.data, saveSettings, system.data, system.reload, models.data, models.reload, queue.data, reloadQueue, uploads, addFiles, removeUpload, clearUploads],
  );

  if (!value) {
    return fallback(settings.error as ApiError | null, () => {
      void settings.reload();
      void system.reload();
      void models.reload();
    });
  }
  return <Context.Provider value={value}>{children}</Context.Provider>;
}
