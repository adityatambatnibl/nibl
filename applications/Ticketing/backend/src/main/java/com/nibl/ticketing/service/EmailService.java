package com.nibl.ticketing.service;

import com.nibl.ticketing.entity.Ticket;
import com.nibl.ticketing.entity.User;

public interface EmailService {
    void sendTicketAssignedToEngineer(Ticket ticket, User engineer);
    void sendTicketStatusUpdateToUser(Ticket ticket, User user, String status);

    /** Mail settings (never the password) + result of the last mail sent. Admin dashboard. */
    java.util.Map<String, Object> status();

    /** Sends one test mail now (not in the background). Returns null when the mail server accepted it, else the reason. */
    String sendTest(String to);
}