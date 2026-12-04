// Starts Swagger UI on /api/docs. Kept in a file, not inline in the page, so
// the Content-Security-Policy can refuse inline scripts (no 'unsafe-inline').
window.ui = SwaggerUIBundle({
  url: "/api/openapi.json",
  dom_id: "#swagger-ui",
  layout: "BaseLayout",
  deepLinking: true,
  showExtensions: true,
  showCommonExtensions: true,
  presets: [SwaggerUIBundle.presets.apis, SwaggerUIBundle.SwaggerUIStandalonePreset],
});
