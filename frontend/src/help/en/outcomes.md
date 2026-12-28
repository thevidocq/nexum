# States and outcomes

## The outcomes

| Outcome | When to use it | Example |
| --- | --- | --- |
| **True positive – malicious** | A real attack or compromise | Sign-in with a stolen password, then a mail forwarding rule |
| **True positive – authorised activity** | It really happened, and it was approved | A scan by the company's scanner |
| **Benign** | Expected behaviour, the rule worked | Sign-in from abroad by an employee on a trip |
| **False positive** | The rule was wrong: what it reports did not happen | The rule misreads a field |
| **Duplicate** | The same case as another alarm | The original must be named |

**Undetermined** is not a closing outcome: the agent proposes it when the data is not enough, and the choice stays with you.

### The most common doubts

- **Authorised or benign?** If there is an authorisation (a ticket, a change, a manager who confirms) it is *authorised*. If it is simply normal, it is *benign*.
- **Benign or false positive?** If the fact happened it is *benign*. If the rule reported something that did not happen it is a *false positive*.
- **An attack that failed?** It is *malicious*: the intention was there. Write in the note that it was blocked.

Choosing well matters: the agent uses the false positives already closed to assess the next alarms of the same rule.

## The states

*New*, *In series*, *In charge*, *Waiting for organization*, *Escalated*, *Closed*. What they mean and how they change is in [The life of an alarm](?topic=flow-states).

## The severities

| Severity | Indication |
| --- | --- |
| **Critical** | Damage under way or about to happen: ransomware, control of a domain |
| **High** | Probable compromise: look at it at once |
| **Medium** | Suspicious, to verify within the shift |
| **Low** | Unlikely, or of limited impact |

The severity comes from the SIEM, through the source's mapping. A rule of the customer can raise it. The agent can only **propose** another.

## The state of a verdict

| State | Meaning |
| --- | --- |
| **To approve** | Ready, waiting for your decision |
| **Requires an analyst** | There is a doubt to settle |
| **In the case** | Decided with the verdict of the case |
| **Approved**, **Rejected** | Already decided, with who and when |
| **Superseded** | The alarm it was about is no longer in the case: to be done again |
