package com.nibl.ticketing.repository;

import com.nibl.ticketing.entity.TicketMessage;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import org.springframework.stereotype.Repository;
import org.springframework.transaction.annotation.Transactional;

import java.util.List;

@Repository
public interface TicketMessageRepository extends JpaRepository<TicketMessage, Long> {

    List<TicketMessage> findByTicketIdOrderByCreatedAtAsc(Long ticketId);

    @Transactional
    void deleteByTicketId(Long ticketId);

    /** Needed before a user is deleted (the message keeps a link to its sender). */
    @Transactional
    void deleteBySenderId(Long senderId);

    /** Needed before a user is deleted: the chats of the tickets that go with them. */
    @Transactional
    void deleteByTicketCreatedById(Long userId);

    /**
     * Unread chat messages of one user: messages of other people, in open tickets the user
     * takes part in (raised it, is the engineer, or has written in it), newer than the last
     * message that user opened.
     */
    @Query("select count(m) from TicketMessage m join m.ticket t left join t.createdBy c left join t.assignedEngineer a " +
           "where m.sender.id <> :uid and t.status <> com.nibl.ticketing.enums.TicketStatus.RESOLVED " +
           "and (c.id = :uid or a.id = :uid or exists (select 1 from TicketMessage x where x.ticket = t and x.sender.id = :uid)) " +
           "and m.id > coalesce((select r.lastReadMessageId from TicketChatRead r where r.ticketId = t.id and r.userId = :uid), 0)")
    long countUnreadFor(@Param("uid") Long userId);

    @Query("select coalesce(max(m.id), 0) from TicketMessage m where m.ticket.id = :tid")
    long maxIdOfTicket(@Param("tid") Long ticketId);
}
