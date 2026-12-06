import axios from "axios";

const API = "/ticketing/api/tickets";

const getHeaders = () => ({}); // Authorization is added in session.js

// Only these types may open in a browser tab. Anything else (html, svg, ...) is downloaded, never shown:
// a page opened from a blob: address runs with this site's rights.
const SAFE_INLINE = ["application/pdf", "image/png", "image/jpeg", "image/jpg", "text/plain"];
const baseType = (ct) => (ct || "").split(";")[0].trim().toLowerCase();

export const createTicket = (ticket) => {
  return axios.post(API, ticket, getHeaders());
};

export const getTickets = () => {
  return axios.get(`${API}/my`, getHeaders());
};

export const viewAttachment = async (fileName) => {
  try {
    const response = await axios.get(`/ticketing/api/tickets/attachments/${fileName}`, {
            responseType: "blob",
    });
    const contentType = response.headers["content-type"] || "application/octet-stream";
    if (!SAFE_INLINE.includes(baseType(contentType))) {
      await downloadAttachment(fileName);       // not a safe type: save it, do not open it
      return;
    }
    const fileBlob = new Blob([response.data], { type: baseType(contentType) });
    const fileUrl = window.URL.createObjectURL(fileBlob);
    window.open(fileUrl, "_blank", "noopener,noreferrer");
  } catch (error) {
    console.error("Error opening attachment:", error);
    alert("Could not open attachment.");
  }
};

export const downloadAttachment = async (fileName) => {
  try {
    const response = await axios.get(`/ticketing/api/tickets/attachments/${fileName}`, {
            responseType: "blob",
    });
    const fileBlob = new Blob([response.data], { type: "application/octet-stream" });
    const fileUrl = window.URL.createObjectURL(fileBlob);

    const cleanFileName = fileName.includes("_")
      ? fileName.substring(fileName.indexOf("_") + 1)
      : fileName;

    const link = document.createElement("a");
    link.href = fileUrl;
    link.setAttribute("download", cleanFileName);
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    window.URL.revokeObjectURL(fileUrl);
  } catch (error) {
    console.error("Error downloading attachment:", error);
    alert("Could not download attachment.");
  }
};