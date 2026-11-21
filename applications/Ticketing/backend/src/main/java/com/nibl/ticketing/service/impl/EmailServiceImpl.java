package com.nibl.ticketing.service.impl;

import com.nibl.ticketing.entity.Ticket;
import com.nibl.ticketing.entity.User;
import com.nibl.ticketing.service.EmailService;
import jakarta.mail.internet.MimeMessage;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.mail.javamail.JavaMailSender;
import org.springframework.mail.javamail.MimeMessageHelper;
import org.springframework.scheduling.annotation.Async;
import org.springframework.stereotype.Service;

@Service
@RequiredArgsConstructor
@Slf4j
public class EmailServiceImpl implements EmailService {

    private final JavaMailSender mailSender;
    private final org.springframework.messaging.simp.SimpMessagingTemplate messaging;

    @Value("${spring.mail.username}")
    private String senderEmail;

    @Value("${app.email-enabled:true}")
    private boolean emailEnabled;

    @Value("${app.base-url:http://nibl/ticketing}")
    private String baseUrl;

    @Value("${spring.mail.host:}")
    private String smtpHost;

    @Value("${spring.mail.port:0}")
    private int smtpPort;

    @Value("${spring.mail.password:}")
    private String smtpPassword;

    // Result of the last mail. A failed mail used to be visible only in the backend log.
    private volatile java.time.LocalDateTime lastAt;
    private volatile String lastTo;
    private volatile String lastError;          // null = last mail was accepted by the mail server

    private void ok(String to, String kind, Long ticketId) {
        lastAt = java.time.LocalDateTime.now(); lastTo = to; lastError = null;
        announce(true, to, kind, ticketId, null);
    }

    private void failed(String to, String kind, Long ticketId, Throwable e) {
        lastAt = java.time.LocalDateTime.now(); lastTo = to; lastError = describe(e);
        log.error("E-MAIL NOT SENT to {}: {}", to, lastError);
        announce(false, to, kind, ticketId, lastError);
    }

    /** Pop-up on the screens: "e-mail sent to ab***@nibl.in". The address is masked. */
    private void announce(boolean ok, String to, String kind, Long ticketId, String error) {
        try {
            java.util.Map<String, Object> m = new java.util.LinkedHashMap<>();
            m.put("ok", ok); m.put("kind", kind); m.put("ticketId", ticketId);
            m.put("to", mask(to)); m.put("error", error);
            messaging.convertAndSend("/topic/mail", m);
        } catch (Exception ignored) { /* a missing pop-up must never break mail */ }
    }

    private static String mask(String email) {
        if (email == null) return "";
        int at = email.indexOf('@');
        if (at < 1) return email;
        return email.substring(0, Math.min(2, at)) + "***" + email.substring(at);
    }

    /** The whole cause chain, e.g. "Authentication failed; 535-5.7.8 Username and Password not accepted". */
    private static String describe(Throwable e) {
        StringBuilder sb = new StringBuilder();
        for (Throwable t = e; t != null && sb.length() < 600; t = t.getCause()) {
            String m = t.getMessage() == null ? t.getClass().getSimpleName() : t.getMessage().trim();
            if (sb.indexOf(m) < 0) { if (sb.length() > 0) sb.append(" | "); sb.append(m); }
            if (t.getCause() == t) break;
        }
        return sb.toString().replaceAll("\\s+", " ");
    }

    @Override
    public java.util.Map<String, Object> status() {
        java.util.Map<String, Object> m = new java.util.LinkedHashMap<>();
        m.put("enabled", emailEnabled);
        m.put("host", smtpHost);
        m.put("port", smtpPort);
        m.put("from", senderEmail);
        m.put("passwordSet", smtpPassword != null && !smtpPassword.isBlank());
        m.put("lastAt", lastAt == null ? null : lastAt.toString());
        m.put("lastTo", lastTo);
        m.put("lastOk", lastAt == null ? null : lastError == null);
        m.put("lastError", lastError);
        return m;
    }

    @Override
    public String sendTest(String to) {
        if (!emailEnabled) {
            return "E-mail is switched OFF (EMAIL_ENABLED=false). START-DEV.bat does this on purpose - start the backend with run-dev.bat.";
        }
        try {
            MimeMessage message = mailSender.createMimeMessage();
            MimeMessageHelper helper = new MimeMessageHelper(message, false, "UTF-8");
            helper.setFrom(senderEmail, "NIBL IT Support");
            helper.setTo(to);
            helper.setSubject("[IT Support] Test e-mail");
            helper.setText("This is a test e-mail from NIBL IT Support (" + baseUrl + "). If you can read it, e-mail works.");
            mailSender.send(message);
            ok(to, "test", null);
            return null;
        } catch (Exception e) {
            failed(to, "test", null, e);
            return lastError;
        }
    }

    /** Ticket text is typed by users - never put it into the HTML unescaped. */
    private static String esc(Object v) {
        return v == null ? "" : org.springframework.web.util.HtmlUtils.htmlEscape(String.valueOf(v));
    }

    @Override
    @Async
    public void sendTicketAssignedToEngineer(Ticket ticket, User engineer) {
        if (!emailEnabled || engineer == null || engineer.getEmail() == null) {
            return;
        }

        try {
            MimeMessage message = mailSender.createMimeMessage();
            MimeMessageHelper helper = new MimeMessageHelper(message, true, "UTF-8");

            helper.setFrom(senderEmail, "NIBL IT Support");
            helper.setTo(engineer.getEmail());
            helper.setSubject("[New Ticket Assigned] Ticket #" + ticket.getId() + " - " + ticket.getTitle());

            String creatorName = ticket.getCreatedBy() != null 
                    ? ticket.getCreatedBy().getFirstName() + " " + ticket.getCreatedBy().getLastName() 
                    : "Employee";
            String creatorEmail = ticket.getCreatedBy() != null ? ticket.getCreatedBy().getEmail() : "N/A";

            String htmlBody = String.format(
                "<div style='font-family: Arial, sans-serif; max-width: 600px; border: 1px solid #e5e7eb; border-radius: 8px; padding: 20px;'>"
                + "<h2 style='color: #991b1b; margin-top: 0;'>New Ticket Assigned</h2>"
                + "<p>Hello <strong>%s %s</strong>,</p>"
                + "<p>A new IT support ticket has been assigned to you:</p>"
                + "<table style='width: 100%%; border-collapse: collapse; margin: 15px 0;'>"
                + "  <tr><td style='padding: 8px; font-weight: bold; background: #f3f4f6;'>Ticket ID:</td><td style='padding: 8px;'>#%d</td></tr>"
                + "  <tr><td style='padding: 8px; font-weight: bold; background: #f3f4f6;'>Title:</td><td style='padding: 8px;'>%s</td></tr>"
                + "  <tr><td style='padding: 8px; font-weight: bold; background: #f3f4f6;'>Priority:</td><td style='padding: 8px;'>%s</td></tr>"
                + "  <tr><td style='padding: 8px; font-weight: bold; background: #f3f4f6;'>Created By:</td><td style='padding: 8px;'>%s (%s)</td></tr>"
                + "  <tr><td style='padding: 8px; font-weight: bold; background: #f3f4f6;'>Description:</td><td style='padding: 8px;'>%s</td></tr>"
                + "</table>"
                + "<p>Please log in to the <a href='http://localhost:5173/' style='color: #991b1b; font-weight: bold;'>Engineer Portal</a> to take action.</p>"
                + "<br/><p style='color: #6b7280; font-size: 12px;'>This is an automated notification from NRB Support.</p>"
                + "</div>",
                esc(engineer.getFirstName()), esc(engineer.getLastName()),
                ticket.getId(),
                esc(ticket.getTitle()),
                ticket.getPriority(),
                esc(creatorName), esc(creatorEmail),
                ticket.getDescription() != null ? esc(ticket.getDescription()) : "No description provided."
            );

            htmlBody = htmlBody.replace("http://localhost:5173/", baseUrl.replaceAll("/+$", "") + "/");
            helper.setText(htmlBody, true);
            mailSender.send(message);
            ok(engineer.getEmail(), "assigned", ticket.getId());
            log.info("Ticket assignment email successfully sent to engineer: {}", engineer.getEmail());
        } catch (Exception e) {
            failed(engineer.getEmail(), "assigned", ticket.getId(), e);
        }
    }

    @Override
    @Async
    public void sendTicketStatusUpdateToUser(Ticket ticket, User user, String status) {
        if (!emailEnabled || user == null || user.getEmail() == null) {
            return;
        }

        try {
            MimeMessage message = mailSender.createMimeMessage();
            MimeMessageHelper helper = new MimeMessageHelper(message, true, "UTF-8");

            boolean isResolved = "RESOLVED".equalsIgnoreCase(status);
            String actionName = isResolved ? "Resolved" : "Rejected";
            String actionColor = isResolved ? "#16a34a" : "#dc2626";

            helper.setFrom(senderEmail, "NIBL IT Support");
            helper.setTo(user.getEmail());
            helper.setSubject(String.format("[Ticket %s] Ticket #%d - %s", actionName, ticket.getId(), ticket.getTitle()));

            String engineerName = ticket.getAssignedEngineer() != null 
                    ? ticket.getAssignedEngineer().getFirstName() + " " + ticket.getAssignedEngineer().getLastName() 
                    : "IT Support Team";

            String htmlBody = String.format(
                "<div style='font-family: Arial, sans-serif; max-width: 600px; border: 1px solid #e5e7eb; border-radius: 8px; padding: 20px;'>"
                + "<h2 style='color: %s; margin-top: 0;'>Your Ticket Has Been %s</h2>"
                + "<p>Hello <strong>%s %s</strong>,</p>"
                + "<p>Your submitted ticket status is now: <strong style='color: %s;'>%s</strong>.</p>"
                + "<table style='width: 100%%; border-collapse: collapse; margin: 15px 0;'>"
                + "  <tr><td style='padding: 8px; font-weight: bold; background: #f3f4f6;'>Ticket ID:</td><td style='padding: 8px;'>#%d</td></tr>"
                + "  <tr><td style='padding: 8px; font-weight: bold; background: #f3f4f6;'>Title:</td><td style='padding: 8px;'>%s</td></tr>"
                + "  <tr><td style='padding: 8px; font-weight: bold; background: #f3f4f6;'>Current Status:</td><td style='padding: 8px; font-weight: bold; color: %s;'>%s</td></tr>"
                + "  <tr><td style='padding: 8px; font-weight: bold; background: #f3f4f6;'>Handled By:</td><td style='padding: 8px;'>%s</td></tr>"
                + "</table>"
                + "<p>You can view full details in your <a href='http://localhost:5173/' style='color: #991b1b; font-weight: bold;'>User Portal</a>.</p>"
                + "<br/><p style='color: #6b7280; font-size: 12px;'>Thank you for reaching out to NRB Support.</p>"
                + "</div>",
                actionColor, actionName,
                esc(user.getFirstName()), esc(user.getLastName()),
                actionColor, status,
                ticket.getId(),
                esc(ticket.getTitle()),
                actionColor, status,
                esc(engineerName)
            );

            htmlBody = htmlBody.replace("http://localhost:5173/", baseUrl.replaceAll("/+$", "") + "/");
            helper.setText(htmlBody, true);
            mailSender.send(message);
            ok(user.getEmail(), isResolved ? "resolved" : "rejected", ticket.getId());
            log.info("Ticket status update email successfully sent to user: {}", user.getEmail());
        } catch (Exception e) {
            failed(user.getEmail(), "RESOLVED".equalsIgnoreCase(status) ? "resolved" : "rejected", ticket.getId(), e);
        }
    }
}