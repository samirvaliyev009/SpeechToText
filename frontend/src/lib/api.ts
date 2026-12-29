export type Status = "preparing" | "ready" | "queued" | "processing" | "done" | "failed" | "cancelled";
export type Language = "az" | "auto" | "az+ru" | "ru" | "tr" | "en";
export type Device = "auto" | "cpu" | "cuda";
export type AudioMode = "standard" | "off" | "denoise";
export type ExportFormat = "txt" | "docx" | "pdf" | "srt" | "vtt" | "json";

export interface Recording {
  id: string;
  filename: string;
  size_bytes: number;
  duration: number;
  codec: string | null;
  created_at: string;
  status: Status;
  error: string | null;
  warning: string | null;
  media_ready: boolean;
  language: Language;
  detected_language: string | null;
  detected_probability: number | null;
  model: string | null;
  model_name: string;
  device: string | null;
  processing_seconds: number | null;
  transcribed_at: string | null;
  word_count: number;
  edited: boolean;
  has_text: boolean;
}

/** [word, start, end, probability] */
export type Word = [string, number, number, number];

export interface Segment {
  id: number;
  start: number;
  end: number;
  text: string;
  tail: string;
  original_text: string;
  guess: string | null;
  confidence: "ok" | "uncertain" | "unclear";
  score: number;
  language: string | null;
  words: Word[] | null;
  edited: boolean;
  reviewed: boolean;
}

export interface Live {
  recording_id: string;
  stage: "loading" | "extracting" | "transcribing";
  position: number;
  duration: number;
  progress: number;
  elapsed: number;
  remaining: number | null;
  device: string;
}

export interface RecordingDetail extends Recording {
  segments: Segment[];
  live: Live | null;
  last_job: { status: string; error: string | null; model_name: string; is_active: boolean } | null;
  word_threshold: number;
}

export interface QueueItem {
  recording_id: string;
  filename: string;
  duration: number;
  status: "queued" | "processing";
  model_name: string;
  language: Language;
  live: Live | null;
}

export interface Queue {
  items: QueueItem[];
  preparing: { recording_id: string; filename: string }[];
  remaining_seconds: number;
}

export interface Settings {
  default_language: Language;
  model: string;
  device: Device;
  audio_mode: AudioMode;
  playback_bitrate: 64 | 96 | 128 | 192;
  export_format: ExportFormat;
  export_timestamps: boolean;
  autosave: boolean;
  max_upload_mb: number;
  vocabulary: string;
}

export interface Model {
  id: string;
  name: string;
  description: string;
  download_bytes: number;
  disk_gb: number | null;
  ram_gb: number | null;
  wer_az: number | null;
  cpu_speed: number | null;
  multilingual: boolean | null;
  source: string | null;
  license: string | null;
  installed: boolean;
  custom: boolean;
  download: {
    status: "downloading" | "installing" | "done" | "failed" | "cancelled";
    done_bytes: number;
    total_bytes: number;
    error: string | null;
  } | null;
}

export interface Models {
  models: Model[];
  recommended: string;
  auto: string | null;
}

export interface SystemInfo {
  version: string;
  hardware: {
    cpu_name: string;
    physical_cores: number;
    logical_cores: number;
    ram_gb: number;
    gpu_name: string | null;
    vram_gb: number;
    gpu_usable: boolean;
    gpu_note: string | null;
    system: string;
  };
  gpu_error: string | null;
  database: string;
  ffmpeg: string | null;
  data_dir: string;
  disk_free_gb: number;
  recommended_model: string;
  extensions: string[];
}

export interface Estimate {
  audio_seconds: number;
  processing_seconds: number;
  measured: boolean;
  device: string;
  ram_needed_gb: number;
  ram_free_gb: number;
  disk_needed_gb: number;
  disk_free_gb: number;
  large: boolean;
  warnings: string[];
  /** Files with damaged parts: only the readable part can be transcribed. */
  damaged: string[];
  model: string;
  model_name: string;
  multilingual: boolean | null;
}

export interface Failure {
  key: string;
  recording_id: string;
  filename: string;
  error: string | null;
  when: string;
  model_name: string;
  can_retry: boolean;
}

export interface DashboardData {
  recordings: number;
  transcribed: number;
  audio_seconds: number;
  words: number;
  series: { date: string; minutes: number; words: number; recordings: number }[];
  recent: Recording[];
  failures: Failure[];
}

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

const OFFLINE = "Proqramla əlaqə yoxdur. start.bat faylını işə salın və səhifəni yeniləyin.";

export async function api<T>(path: string, options: { method?: string; body?: unknown; keepalive?: boolean } = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method: options.method ?? (options.body === undefined ? "GET" : "POST"),
      headers: options.body === undefined ? undefined : { "Content-Type": "application/json" },
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      keepalive: options.keepalive,
    });
  } catch {
    throw new ApiError(OFFLINE, 0);
  }
  if (!response.ok) {
    let message = `Xəta baş verdi (${response.status}).`;
    try {
      const data = await response.json();
      if (typeof data.detail === "string") message = data.detail;
    } catch {
      /* the default message stays */
    }
    throw new ApiError(message, response.status);
  }
  return response.json() as Promise<T>;
}

export function uploadFile(file: File, onProgress: (share: number) => void): { promise: Promise<Recording>; abort: () => void } {
  const request = new XMLHttpRequest();
  const promise = new Promise<Recording>((resolve, reject) => {
    request.open("POST", `/api/uploads?filename=${encodeURIComponent(file.name)}`);
    request.setRequestHeader("Content-Type", "application/octet-stream");
    request.upload.onprogress = (event) => event.total && onProgress(event.loaded / event.total);
    request.onload = () => {
      let data: unknown = null;
      try {
        data = JSON.parse(request.responseText);
      } catch {
        /* handled below */
      }
      if (request.status === 201) resolve(data as Recording);
      else reject(new ApiError((data as { detail?: string } | null)?.detail ?? "Yükləmə alınmadı.", request.status));
    };
    request.onerror = () => reject(new ApiError(OFFLINE, 0));
    request.onabort = () => reject(new ApiError("Yükləmə ləğv edildi.", -1));
    request.send(file);
  });
  return { promise, abort: () => request.abort() };
}

export function exportUrl(id: string, format: ExportFormat, timestamps: boolean, markUncertain: boolean): string {
  return `/api/recordings/${id}/export?format=${format}&timestamps=${timestamps}&mark_uncertain=${markUncertain}`;
}

function clickLink(url: string, filename: string): void {
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
}

/** Fetches the file first, so that an error is reported instead of being saved as a file. */
export async function downloadExport(url: string): Promise<string> {
  let response: Response;
  try {
    response = await fetch(url);
  } catch {
    throw new ApiError(OFFLINE, 0);
  }
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    throw new ApiError(data?.detail ?? "Faylı hazırlamaq alınmadı.", response.status);
  }
  const header = response.headers.get("content-disposition") ?? "";
  const encoded = /filename\*=UTF-8''([^;]+)/.exec(header)?.[1];
  const filename = encoded ? decodeURIComponent(encoded) : "transkripsiya";
  const blobUrl = URL.createObjectURL(await response.blob());
  clickLink(blobUrl, filename);
  setTimeout(() => URL.revokeObjectURL(blobUrl), 30_000);
  return filename;
}

/** The original can be very large, so the browser downloads it directly. */
export function downloadOriginal(recording: Recording): void {
  clickLink(`/api/recordings/${recording.id}/original`, recording.filename);
}
