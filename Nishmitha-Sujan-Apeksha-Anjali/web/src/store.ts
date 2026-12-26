/** Browser storage and the address bar, for places that may refuse them: private windows, embedded pages. */
const attempt = <T,>(f: () => T, otherwise: T): T => { try { return f(); } catch { return otherwise; } };

export const kept = {
  get: (key: string) => attempt(() => localStorage.getItem(key), null),
  set: (key: string, value: string) => attempt(() => localStorage.setItem(key, value), undefined),
};
let secret = "";
export const accessKey = {
  get: () => attempt(() => sessionStorage.getItem("rpa-key"), null) ?? secret,
  set: (key: string) => { secret = key; attempt(() => sessionStorage.setItem("rpa-key", key), undefined); },
};
export const setAddress = (hash: string) => attempt(() => history.replaceState(null, "", hash || location.pathname), undefined);

let session = attempt(() => sessionStorage.getItem("rpa-session") ?? "", "");
export const connection = {
  get: () => session,
  save(token: string) {
    session = token;
    attempt(() => sessionStorage.setItem("rpa-session", token), undefined);
  },
  clear() {
    session = "";
    attempt(() => { sessionStorage.removeItem("rpa-session"); sessionStorage.removeItem("rpa-history"); }, undefined);
  },
};
export const sessionHistory = {
  get: () => attempt(() => sessionStorage.getItem("rpa-history"), null),
  set: (value: string) => attempt(() => sessionStorage.setItem("rpa-history", value), undefined),
};
