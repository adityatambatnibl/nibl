package com.nibl.ticketing.controller;

import com.nibl.ticketing.entity.Ticket;
import com.nibl.ticketing.entity.TicketMessage;
import com.nibl.ticketing.entity.User;
import com.nibl.ticketing.enums.Role;
import com.nibl.ticketing.enums.TicketStatus;
import com.nibl.ticketing.entity.TicketChatRead;
import com.nibl.ticketing.repository.TicketChatReadRepository;
import com.nibl.ticketing.repository.TicketMessageRepository;
import com.nibl.ticketing.repository.TicketRepository;
import com.nibl.ticketing.service.UserService;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.messaging.simp.SimpMessagingTemplate;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

import java.util.*;

/**
 * Coordination chat of one ticket (user <-> engineer <-> admin). Open while the ticket is
 * open; the messages are deleted when the ticket is resolved.
 *
 * Who may read / write: the ADMIN, the engineer the ticket is assigned to, and the person
 * who raised it. The live channel (/topic/ticket-messages/{id}) is not private, so it only
 * carries "a new message exists" - the text is always fetched here, with the sign-in.
 */
@RestController
@RequestMapping("/api/tickets")
@RequiredArgsConstructor
public class TicketMessageController {

    private static final int MAX_LENGTH = 2000;

    private final TicketMessageRepository messages;
    private final TicketChatReadRepository reads;
    private final TicketRepository tickets;
    private final UserService userService;
    private final SimpMessagingTemplate messaging;

    /** Number of unread chat messages of the signed-in user (shown on the portal card). */
    @GetMapping("/chat-unread")
    public Map<String, Object> unread() {
        User me = userService.getLoggedInUser();
        long n = me == null ? 0 : messages.countUnreadFor(me.getId());
        return Map.of("count", n);
    }

    @GetMapping("/{ticketId}/messages")
    public List<Map<String, Object>> getMessages(@PathVariable Long ticketId) {
        Ticket ticket = ticket(ticketId);
        User me = userService.getLoggedInUser();
        requireAccess(me, ticket);
        if (ticket.getStatus() == TicketStatus.RESOLVED) return List.of();     // chat is closed
        List<Map<String, Object>> out = new ArrayList<>();
        for (TicketMessage m : messages.findByTicketIdOrderByCreatedAtAsc(ticketId)) out.add(dto(m));
        markRead(ticketId, me.getId());                                        // opening the chat = read
        return out;
    }

    private void markRead(Long ticketId, Long userId) {
        try {
            long last = messages.maxIdOfTicket(ticketId);
            TicketChatRead r = reads.findByTicketIdAndUserId(ticketId, userId).orElseGet(TicketChatRead::new);
            r.setTicketId(ticketId);
            r.setUserId(userId);
            r.setLastReadMessageId(last);
            reads.save(r);
        } catch (Exception ignored) {
            // the counter is a convenience; it must never break the chat
        }
    }

    @PostMapping("/{ticketId}/messages")
    public Map<String, Object> sendMessage(@PathVariable Long ticketId, @RequestBody Map<String, String> payload) {
        Ticket ticket = ticket(ticketId);
        User sender = userService.getLoggedInUser();
        requireAccess(sender, ticket);
        if (ticket.getStatus() == TicketStatus.RESOLVED) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "The chat is closed for resolved tickets.");
        }
        String text = payload == null ? null : payload.get("message");
        if (text == null || text.trim().isEmpty()) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "The message is empty.");
        }
        text = text.trim();
        if (text.length() > MAX_LENGTH) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "The message is too long (max " + MAX_LENGTH + " characters).");
        }

        TicketMessage m = new TicketMessage();
        m.setTicket(ticket);
        m.setSender(sender);
        m.setMessage(text);
        TicketMessage saved = messages.save(m);
        // First message of this person in this ticket: treat what came before as seen (the chat
        // window loads it before they can type). Later messages of others stay unread until the
        // chat is opened again - posting must not silently mark them as read.
        if (reads.findByTicketIdAndUserId(ticketId, sender.getId()).isEmpty()) {
            TicketChatRead r = new TicketChatRead();
            r.setTicketId(ticketId);
            r.setUserId(sender.getId());
            r.setLastReadMessageId(saved.getId());
            try { reads.save(r); } catch (Exception ignored) { }
        }

        Map<String, Object> ping = new HashMap<>();       // no text, no names
        ping.put("ticketId", ticketId);
        ping.put("id", saved.getId());
        messaging.convertAndSend("/topic/ticket-messages/" + ticketId, ping);
        return dto(saved);
    }

    private Ticket ticket(Long id) {
        return tickets.findById(id).orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "Ticket not found."));
    }

    private void requireAccess(User user, Ticket t) {
        boolean ok = user != null && (user.getRole() == Role.ADMIN
                || (t.getAssignedEngineer() != null && Objects.equals(t.getAssignedEngineer().getId(), user.getId()))
                || (t.getCreatedBy() != null && Objects.equals(t.getCreatedBy().getId(), user.getId())));
        if (!ok) throw new ResponseStatusException(HttpStatus.FORBIDDEN, "You cannot use the chat of this ticket.");
    }

    private Map<String, Object> dto(TicketMessage msg) {
        Map<String, Object> map = new HashMap<>();
        map.put("id", msg.getId());
        map.put("message", msg.getMessage());
        map.put("createdAt", msg.getCreatedAt() != null ? msg.getCreatedAt().toString() : null);
        User s = msg.getSender();
        if (s != null) {
            Map<String, Object> sm = new HashMap<>();
            sm.put("id", s.getId());
            sm.put("email", s.getEmail());
            sm.put("firstName", s.getFirstName());
            sm.put("lastName", s.getLastName());
            sm.put("role", s.getRole() != null ? s.getRole().name() : "USER");
            map.put("sender", sm);
        }
        return map;
    }
}
