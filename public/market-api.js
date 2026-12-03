export async function readListingPages(url, key, token) {
  const first = await api(url, null, token);
  const items = new Map(first[key].map(item => [item.id, item]));
  let pageLength = first[key].length;
  let offset = pageLength;
  while (pageLength === 100) {
    const next = await api(url + (url.includes("?") ? "&" : "?") + "offset=" + offset, null, token);
    for (const item of next[key]) items.set(item.id, item);
    pageLength = next[key].length;
    offset += pageLength;
  }
  return {...first, [key]: [...items.values()]};
}

export async function api(url, data, token) {
  const options = { headers: { Accept: "application/json" }, cache: "no-store" };
  if (data) {
    options.method = "POST";
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(data);
  }
  if (token) options.headers.Authorization = "Bearer " + token;
  const response = await fetch(url, options);
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload.error || "The marketplace could not complete this request.");
  return payload;
}

