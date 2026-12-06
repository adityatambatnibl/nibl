import axios from "axios";

const ENGINEER_API = "/ticketing/api/engineers";
const TICKET_API = "/ticketing/api/tickets";

const getHeaders = () => ({}); // Authorization is added in session.js

// Engineer CRUD
export const getEngineers = () => {
  return axios.get(ENGINEER_API, getHeaders());
};

export const createEngineer = (engineer) => {
  return axios.post(ENGINEER_API, engineer, getHeaders());
};

export const deleteEngineer = (id) => {
  return axios.delete(`${ENGINEER_API}/${id}`, getHeaders());
};

// Logged-in Engineer Profile
export const getEngineerProfile = () => {
  return axios.get(`${ENGINEER_API}/profile`, getHeaders());
};

// Assigned Tickets
export const getEngineerTickets = () => {
  return axios.get(`${TICKET_API}/assigned`, getHeaders());
};

// Update Ticket Status
export const updateTicketStatus = (id, status) => {
  return axios.put(
    `${TICKET_API}/${id}/status?status=${status}`,
    {},
    getHeaders()
  );
};