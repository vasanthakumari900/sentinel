// Transient in-memory holder for the access token captured from the login
// response body. The persistent, secure session storage remains the HttpOnly
// `sentinel_access_token` cookie set by the backend (sent automatically with
// `credentials: "include"`). This holder lets protected requests attach an
// `Authorization: Bearer` header without reading the HttpOnly cookie from JS.
let accessToken: string | null = null;

export const authTokenStore = {
  get: (): string | null => accessToken,
  set: (token: string | null) => {
    accessToken = token;
  },
  clear: () => {
    accessToken = null;
  },
};
