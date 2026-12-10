/**
 * Pictures sent with Send feedback (backend/feedback). Each one is redrawn on
 * a canvas before it is sent: that drops its metadata (camera, the place a
 * photo was taken) and shrinks large ones, and gives the server only PNG or
 * JPEG, the two types it accepts.
 */

/** Same limits as backend/feedback/schemas.py. */
export const MAXIMUM_IMAGES = 3;
export const MAXIMUM_IMAGE_BYTES = 3 * 1024 * 1024;

/** Longest side after shrinking: screenshot text stays readable. */
const MAXIMUM_SIDE = 2000;
/** A PNG above this is sent as JPEG instead (photos; screenshots stay sharp). */
const PNG_LIMIT = 1.5 * 1024 * 1024;

/** The size that fits within `max` on its longest side, never enlarged. */
export function fitWithin(width: number, height: number, max = MAXIMUM_SIDE): { width: number; height: number } {
  const scale = Math.min(1, max / Math.max(width, height));
  return { width: Math.max(1, Math.round(width * scale)), height: Math.max(1, Math.round(height * scale)) };
}

/** The image files among `files`, up to the room left (`kept` already chosen). */
export function pickImages(files: Iterable<File>, kept: number): { added: File[]; skipped: number } {
  const images = [...files].filter((f) => f.type.startsWith("image/"));
  const room = Math.max(0, MAXIMUM_IMAGES - kept);
  return { added: images.slice(0, room), skipped: images.length - Math.min(images.length, room) };
}

function canvasBlob(canvas: HTMLCanvasElement, type: string, quality?: number): Promise<Blob> {
  return new Promise((resolve, reject) =>
    canvas.toBlob((blob) => (blob ? resolve(blob) : reject(new Error("encode"))), type, quality),
  );
}

/** The picture redrawn without its metadata, at most MAXIMUM_SIDE wide or high. Throws if it can't be read. */
export async function prepareImage(file: File): Promise<Blob> {
  return (await prepareImageWithSize(file)).blob;
}

/** As prepareImage, with the redrawn picture's width and height (Photo album). */
export async function prepareImageWithSize(file: File): Promise<{ blob: Blob; width: number; height: number }> {
  // Turned the way the camera held it, as the user sees it.
  const bitmap = await createImageBitmap(file, { imageOrientation: "from-image" });
  try {
    const { width, height } = fitWithin(bitmap.width, bitmap.height);
    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    const context = canvas.getContext("2d");
    if (!context) throw new Error("canvas");
    // JPEG has no transparency: a white page behind it, not black.
    context.fillStyle = "#fff";
    context.fillRect(0, 0, width, height);
    context.drawImage(bitmap, 0, 0, width, height);
    const png = await canvasBlob(canvas, "image/png");
    if (png.size <= PNG_LIMIT) return { blob: png, width, height };
    const jpeg = await canvasBlob(canvas, "image/jpeg", 0.85);
    if (jpeg.size > MAXIMUM_IMAGE_BYTES) throw new Error("too large");
    return { blob: jpeg, width, height };
  } finally {
    bitmap.close();
  }
}
