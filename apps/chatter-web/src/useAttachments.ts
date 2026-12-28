import { useRef, useState } from "react";
import { deleteFile, uploadFile } from "./api";
import type { PendingFile } from "./Attachments";

/** Owns the files waiting in each composer. A file posts only when its message is sent. */
export function useAttachments() {
  const [attachments, setAttachments] = useState<Record<string, PendingFile[]>>(
    {},
  );
  const attachmentsRef = useRef(attachments);
  attachmentsRef.current = attachments;
  const removedUploads = useRef(new Set<string>());
  const uploadSeq = useRef(0);
  function attachFiles(key: string, files: File[]) {
    const items = files.map((file) => ({
      localId: `u${++uploadSeq.current}`,
      name: file.name,
      size: file.size,
      status: "uploading" as const,
    }));
    setAttachments((old) => ({
      ...old,
      [key]: [...(old[key] ?? []), ...items],
    }));
    items.forEach((item, index) => {
      const update = (patch: Partial<PendingFile>) =>
        setAttachments((old) => ({
          ...old,
          [key]: (old[key] ?? []).map((row) =>
            row.localId === item.localId ? { ...row, ...patch } : row,
          ),
        }));
      uploadFile(files[index]).then(
        (file) => {
          // Removed while uploading: delete it so no orphan remains.
          if (removedUploads.current.has(item.localId))
            void deleteFile(file.id).catch(() => {});
          else update({ status: "ready", file, size: file.size });
        },
        (reason: unknown) =>
          update({
            status: "error",
            error: reason instanceof Error ? reason.message : "Upload failed",
          }),
      );
    });
  }
  function removeAttachment(key: string, localId: string) {
    const item = attachmentsRef.current[key]?.find(
      (row) => row.localId === localId,
    );
    if (item?.status === "uploading") removedUploads.current.add(localId);
    if (item?.file) void deleteFile(item.file.id).catch(() => {});
    setAttachments((old) => ({
      ...old,
      [key]: (old[key] ?? []).filter((row) => row.localId !== localId),
    }));
  }
  function composerFiles(key: string) {
    return {
      files: attachments[key] ?? [],
      onAttach: (files: File[]) => attachFiles(key, files),
      onRemoveFile: (localId: string) => removeAttachment(key, localId),
    };
  }
  /** Files waiting in a composer right now, also from code that started earlier. */
  function pendingFor(key: string) {
    return attachmentsRef.current[key] ?? [];
  }
  function dropSent(key: string, files: PendingFile[]) {
    const sent = new Set(files.map((item) => item.localId));
    setAttachments((old) => ({
      ...old,
      [key]: (old[key] ?? []).filter((row) => !sent.has(row.localId)),
    }));
  }
  return { composerFiles, pendingFor, dropSent };
}
