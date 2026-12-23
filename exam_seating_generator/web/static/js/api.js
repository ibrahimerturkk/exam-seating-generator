/** Talk to the local server. */

const LIMIT = 1024 * 1024;

/** The server is gone, which needs different advice than a refused request. */
export class Offline extends Error {
  constructor() { super("The editor has stopped. Start it again in the terminal, then try again."); }
}

async function request(route, options) {
  let response;
  try { response = await fetch(route, options); } catch { throw new Offline(); }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error ?? "That did not work. Try again.");
  return data;
}

export const get = route => request(route);

export const post = (route, body) => request(route, {
  method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
});

/** Send files as bytes: the server detects encodings such as Turkish Windows. */
export async function fileData(file) {
  const bytes = new Uint8Array(await file.arrayBuffer());
  let binary = "";
  for (let i = 0; i < bytes.length; i += 8192) binary += String.fromCharCode(...bytes.subarray(i, i + 8192));
  return btoa(binary);
}

export async function upload(route, file) {
  if (file.size > LIMIT) throw new Error(`${file.name} is larger than 1 MB. Choose a smaller file.`);
  return post(route, { data: await fileData(file), filename: file.name });
}
