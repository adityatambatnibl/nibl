import axios from "axios";

const API = "/ticketing/api/user";

const getHeaders = () => ({}); // Authorization is added in session.js

export const getUserDashboard = async () => {
  const response = await axios.get( `${API}/dashboard`, getHeaders() );
  return response.data;
};

export const getUserProfile = async () => {
  const response = await axios.get(`${API}/profile`, getHeaders());
  return response.data;
};