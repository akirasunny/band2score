const fallback = "Couldn’t read this project. Use Browse to select it in Finder.";

/** Collect entries during the drop event, before the browser clears the drag store. */
export async function projectFiles(items: DataTransferItemList) {
  if (items.length !== 1) throw new Error("Drop one GarageBand project at a time.");
  const entry = items[0].webkitGetAsEntry?.();
  const form = new FormData();
  let count = 0;
  let bytes = 0;

  async function visit(item: FileSystemEntry, prefix: string) {
    const path = prefix + item.name;
    if (item.isFile) {
      const file = await new Promise<File>((resolve, reject) =>
        (item as FileSystemFileEntry).file(resolve, reject));
      bytes += file.size;
      if (++count > 2048 || bytes > 512 * 1024 * 1024)
        throw new Error("Use Browse for projects over 512 MB or 2,048 files.");
      form.append(path, file);
    } else {
      const reader = (item as FileSystemDirectoryEntry).createReader();
      // Chrome may deliver a large directory in multiple batches.
      for (;;) {
        const batch = await new Promise<FileSystemEntry[]>((resolve, reject) =>
          reader.readEntries(resolve, reject));
        if (!batch.length) break;
        for (const child of batch) await visit(child, path + "/");
      }
    }
  }

  if (!entry) {
    const file = items[0].getAsFile();
    if (!file || !/\.band\.zip$/i.test(file.name)) throw new Error(fallback);
    form.append(file.name, file);
  } else {
    if (!(entry.isDirectory ? /\.band$/i : /\.band\.zip$/i).test(entry.name))
      throw new Error("Drop a .band folder or .band.zip archive, or use Browse.");
    try {
      await visit(entry, "");
    } catch (error) {
      if (error instanceof DOMException) throw new Error(fallback);
      throw error;
    }
    if (!count) throw new Error(fallback);
  }
  return form;
}
