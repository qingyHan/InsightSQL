import { message } from "antd";

export interface BlobDownloadOptions {
  failureMessage?: string;
  filename: string;
  successMessage: string;
}

export function saveBlobFile(blob: Blob, filename: string) {
  const objectUrl = window.URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = objectUrl;
  link.download = filename;
  link.style.display = "none";
  document.body.appendChild(link);
  link.click();

  setTimeout(() => {
    document.body.removeChild(link);
    window.URL.revokeObjectURL(objectUrl);
  }, 10000);
}

export async function downloadBlobAsset(loader: () => Promise<Blob>, options: BlobDownloadOptions) {
  try {
    const blob = await loader();
    saveBlobFile(blob, options.filename);
    message.success(options.successMessage);
    return true;
  } catch (error) {
    message.error(error instanceof Error ? error.message : (options.failureMessage ?? "下载失败"));
    return false;
  }
}
