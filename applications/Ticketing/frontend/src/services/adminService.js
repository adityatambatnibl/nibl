import axios from "axios";

const API = "/ticketing/api/admin";

// Authorization header: added to every call in src/session.js (portal sign-in)
const getHeaders = () => ({}); // Authorization is added in session.js

export const getDashboardData = async () => {
  const response = await axios.get(`${API}/dashboard`, getHeaders());
  return response.data;
};

export const getProfile = async () => {
  const response = await axios.get(`${API}/profile`,getHeaders());
 return response.data;
};

export const getUsers = () => {
  return axios.get(`${API}/users`, getHeaders());
};

export const setApproval = (id, status, role) => {
  return axios.put(`${API}/users/${id}/approval`, { status, role }, getHeaders());
};

export const setRole = (id, role) => {
  return axios.put(`${API}/users/${id}/role`, { role }, getHeaders());
};

export const setActive = (id, active) => {
  return axios.put(`${API}/users/${id}/active`, { active }, getHeaders());
};

export const deleteUser = (id) => {
  return axios.delete(`${API}/users/${id}`, getHeaders());
};

// E-mail check (admin): settings without password + last result; and one test mail now.
export const getMailStatus = () => axios.get(`${API}/mail-status`).then((r) => r.data);
export const sendTestMail = (to) => axios.post(`${API}/mail-test`, { to }).then((r) => r.data);

export const getTickets = () => {
  return axios.get(`/ticketing/api/tickets`, getHeaders());
};

export const deleteTicket = (id) => {
  return axios.delete(`/ticketing/api/tickets/${id}`, getHeaders());
};