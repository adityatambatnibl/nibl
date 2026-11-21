package com.nibl.ticketing.entity;

import jakarta.persistence.*;
import lombok.*;

/**
 * Per user and ticket: the last chat message that user has seen. Used only for the
 * "unread chat messages" number on the portal card. Plain ids (no foreign keys) so
 * nothing else has to be changed when tickets or users are deleted.
 */
@Entity
@Table(name = "ticket_chat_reads",
       uniqueConstraints = @UniqueConstraint(columnNames = {"ticket_id", "user_id"}))
@Getter
@Setter
@NoArgsConstructor
@AllArgsConstructor
public class TicketChatRead {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(name = "ticket_id", nullable = false)
    private Long ticketId;

    @Column(name = "user_id", nullable = false)
    private Long userId;

    @Column(name = "last_read_message_id", nullable = false)
    private Long lastReadMessageId;
}
