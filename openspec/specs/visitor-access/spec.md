# visitor-access Specification

## Purpose

Decides who may ask the service a question and how often: the visitor's address behind a proxy,
the check that a visitor is in a place the service serves, the US and Canada, and the per-visitor
limits, each off unless turned on.

## Requirements

### Requirement: Take the visitor's address from the proxy's entry

When started with its flag for a proxy, `rfc-serve` SHALL take a visitor's address from the last
entry of the request's `X-Forwarded-For` header, the one the proxy appends, and SHALL ignore every
earlier entry and any other header. Without the flag it SHALL use the connection's address. A last
entry that isn't an IPv4 or IPv6 address, or a request with more than one `X-Forwarded-For` header,
SHALL leave the visitor with no address.

#### Scenario: Entry the proxy appended

- **WHEN** the flag is on and a request arrives with `X-Forwarded-For: 203.0.113.7`
- **THEN** the visitor's address is `203.0.113.7`

#### Scenario: Forged entry before the proxy's

- **WHEN** the flag is on and a request arrives with `X-Forwarded-For: 198.51.100.9,203.0.113.7`
- **THEN** the visitor's address is `203.0.113.7`, and `198.51.100.9` is used for nothing

#### Scenario: Forged Forwarded header

- **WHEN** the flag is on and a request carries a `Forwarded` header naming another address
- **THEN** the visitor's address is still the last `X-Forwarded-For` entry

#### Scenario: No usable entry

- **WHEN** the flag is on and the header is missing, empty, or its last entry isn't an address
- **THEN** the visitor has no address

#### Scenario: Two headers

- **WHEN** the flag is on and a request carries two `X-Forwarded-For` headers
- **THEN** the visitor has no address, whatever either header holds

#### Scenario: Flag off

- **WHEN** the flag is off and a request carries `X-Forwarded-For`
- **THEN** the visitor's address is the connection's, and the header is used for nothing

#### Scenario: IPv4 written as IPv6

- **WHEN** the visitor's address is an IPv4-mapped IPv6 address such as `::ffff:203.0.113.7`
- **THEN** it is treated as the IPv4 address `203.0.113.7`

### Requirement: Answer questions only from the places served

When started with a list of the addresses it serves, `rfc-serve` SHALL check the visitor's address before
answering a question, on every route that can call the answer model. A visitor whose address isn't
in the list, or who has no address, SHALL get status 403, code `REGION_NOT_SERVED` and the message
"Questions are answered only for visitors in the United States and Canada.", before the question is embedded
or a slot is taken.

#### Scenario: Visitor in a place served

- **WHEN** the check is on and a visitor at an address in the list asks a question
- **THEN** the question is answered as it would be with the check off

#### Scenario: Visitor elsewhere

- **WHEN** the check is on and a visitor at an address not in the list asks a question
- **THEN** the response has status 403, code `REGION_NOT_SERVED` and the fixed message, and neither model is called

#### Scenario: Address that can't be placed

- **WHEN** the check is on and the visitor has no address, or a private or loopback one
- **THEN** the response has status 403 and code `REGION_NOT_SERVED`

#### Scenario: Open routes

- **WHEN** the check is on and a visitor outside the places served asks for the page, `/api/corpus`, `/health` or `/ready`
- **THEN** each is served as it is with the check off

#### Scenario: Check off

- **WHEN** `rfc-serve` starts without a list
- **THEN** no visitor is refused for their address

### Requirement: Use a list of IPv4 and IPv6 ranges

The list SHALL be a file, plain or gzipped, of IPv4 and IPv6 address ranges that a country database
places in the countries served, with a line naming its source, date and countries. `rfc-serve` SHALL
read it once at startup, and SHALL exit with status 2 and a usage message naming the flag when the
file is missing, can't be read, holds a line that isn't a range, or holds no range.

#### Scenario: Both families

- **WHEN** the list holds an IPv4 range and an IPv6 range, and visitors at an address in each ask
- **THEN** both are answered

#### Scenario: Territory

- **WHEN** the list was built from a database that places an address in Puerto Rico
- **THEN** that address isn't in the list, and its visitor gets `REGION_NOT_SERVED`

#### Scenario: Bad list

- **WHEN** `rfc-serve` starts with a list file that is empty or holds a line that isn't a range
- **THEN** it exits with status 2 and a usage message naming the flag, before serving

### Requirement: Build the list from DB-IP Lite

The project SHALL hold a script that builds the list from DB-IP Lite's country CSV for the country
codes it's given, keeping only those codes' ranges, merging adjacent ones, and
writing the database's name, month, licence and the codes in the list's source line. It SHALL
refuse a CSV that holds no range for any of the codes.

#### Scenario: Building the list

- **WHEN** the script is given a DB-IP Lite country CSV and the codes `US` and `CA`
- **THEN** it writes a list holding exactly the CSV's `US` and `CA` ranges, merged, with a source line naming DB-IP Lite, the month, CC BY 4.0, `US` and `CA`

#### Scenario: Territory left out

- **WHEN** the CSV places a range in Puerto Rico, `PR`, and the codes are `US` and `CA`
- **THEN** the list doesn't hold that range

#### Scenario: No codes

- **WHEN** the script is given no country code
- **THEN** it exits with a nonzero status and a usage message, and writes no list

#### Scenario: Not a country CSV

- **WHEN** the script is given a file with no range for the codes
- **THEN** it exits with a nonzero status and writes no list

### Requirement: Keep the list of the places served in the repository

The repository SHALL hold the list the image uses, of the US and Canada with the US territories
excluded, built by the script from DB-IP Lite, beside a note that credits DB-IP, links CC BY 4.0,
and gives the commands that refresh it.

#### Scenario: Refreshing the list

- **WHEN** someone follows the note with a newer month of DB-IP Lite
- **THEN** the commands rebuild the list in place, and the next image built holds it

### Requirement: Limit each visitor's questions

When started with its flag for limits, `rfc-serve` SHALL let each visitor ask `POST /api/query` at
most 5 questions in any 60 seconds and 30 in any 24 hours. A question SHALL count when it takes a slot, whatever its
outcome. A question past a limit SHALL get status 429, code `RATE_LIMITED`, the message "You've
asked too many questions. Try again later." and a `Retry-After` header, before it takes a slot.

#### Scenario: Sixth question in a minute

- **WHEN** limits are on and a visitor asks a sixth question within 60 seconds of their first
- **THEN** the response has status 429 and code `RATE_LIMITED`, and neither model is called

#### Scenario: Thirty-first question in a day

- **WHEN** limits are on and a visitor asks a 31st question within 24 hours of their first
- **THEN** the response has status 429 and code `RATE_LIMITED`

#### Scenario: Retry-After

- **WHEN** a question is turned away by a limit
- **THEN** its `Retry-After` is the whole number of seconds, rounded up, until the visitor is under every limit again: when both the minute's and the day's limits are reached, the later of the two times a counted question leaves its window

#### Scenario: Failed questions count

- **WHEN** a visitor's question takes a slot and fails or times out
- **THEN** it counts toward that visitor's limits

#### Scenario: Turned away first

- **WHEN** a visitor's question is invalid, refused for where it comes from, turned away as `BUSY`, or turned away by a limit
- **THEN** it doesn't count toward that visitor's limits

#### Scenario: Other visitors

- **WHEN** one visitor has reached a limit and another visitor asks
- **THEN** the other visitor's question is answered

#### Scenario: Answers without the RFCs

- **WHEN** limits are on, answers without the RFCs are turned on too, and a visitor asks for them
- **THEN** those requests neither count toward nor are refused by the visitor's limits, and the server's own count of those answers bounds them, as it does with limits off

#### Scenario: Limits off

- **WHEN** `rfc-serve` starts without the flag for limits
- **THEN** no visitor is turned away by a limit

### Requirement: Count a visitor by address or IPv6 block

For the limits, a visitor SHALL be an IPv4 address on its own, or the /64 block holding an IPv6
address. Visitors with no address SHALL share one count. The server SHALL keep the counts in memory
only, for at most 10,000 visitors, dropping the one whose last question is oldest to make room, and
SHALL NOT log or store them.

#### Scenario: Addresses in one IPv6 block

- **WHEN** limits are on and questions come from different addresses in one IPv6 /64
- **THEN** they count toward one visitor's limits

#### Scenario: Neighbouring IPv4 addresses

- **WHEN** limits are on and questions come from two IPv4 addresses in one /24
- **THEN** each address has its own limits

#### Scenario: Table full

- **WHEN** limits are on, 10,000 visitors are counted, and a new visitor asks
- **THEN** the new visitor is answered, and the visitor whose last question is oldest is no longer counted

#### Scenario: Restart

- **WHEN** the server restarts
- **THEN** every visitor's count starts again from zero

### Requirement: Say at startup which guards are on

At startup, `rfc-serve` SHALL write on standard error, as one line, whether it takes visitors'
addresses from the proxy, whether it answers only the places its list serves, with the list's
source line, and whether it limits each visitor, with the limits.

#### Scenario: All guards on

- **WHEN** `rfc-serve` starts with all three guards on
- **THEN** standard error holds one line saying so, with the list's source line and the limits 5 a minute and 30 a day

#### Scenario: All guards off

- **WHEN** `rfc-serve` starts with none of them
- **THEN** the line says that every guard is off
