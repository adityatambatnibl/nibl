import axios from "axios";

// Sign-in header is added to every call in src/session.js (portal single sign-on).
const API_BASE = "/ticketing/api/tickets";

/** All coordination messages of one ticket (empty once the ticket is resolved). */
export const getTicketMessages = (ticketId) => axios.get(`${API_BASE}/${ticketId}/messages`);

/** Send one coordination message. */
export const sendTicketMessage = (ticketId, message) =>
  axios.post(`${API_BASE}/${ticketId}/messages`, { message });
