export function getDriveFolderUrl(folderUrl) {
  try {
    const url = new URL(folderUrl);
    const folderPath = "/drive/folders/";
    if (
      !["http:", "https:"].includes(url.protocol) ||
      !["drive.google.com", "www.drive.google.com"].includes(url.hostname) ||
      url.username || url.password || url.port ||
      !url.pathname.startsWith(folderPath) || !url.pathname.slice(folderPath.length).split("/")[0]
    ) {
      return null;
    }
    url.protocol = "https:";
    return url.href;
  } catch {
    return null;
  }
}
