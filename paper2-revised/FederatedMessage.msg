//
// This program is free software: you can redistribute it and/or modify
// it under the terms of the GNU Lesser General Public License as published by
// the Free Software Foundation, either version 3 of the License, or
// (at your option) any later version.
// 
// This program is distributed in the hope that it will be useful,
// but WITHOUT ANY WARRANTY; without even the implied warranty of
// MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
// GNU Lesser General Public License for more details.
// 
// You should have received a copy of the GNU Lesser General Public License
// along with this program.  If not, see http://www.gnu.org/licenses/.
//
//
// FederatedMessage.msg
// Defines the message types for the FL system.
//

message FederatedMessage {
    int round; // Current FL round
    int senderId; // ID of the sender (0 for Server, 1..K for Clients)
    double modelSize; // Size of the model update in bytes
}

message GlobalModel extends FederatedMessage {
    // Sent from Server to Clients
}

message LocalUpdate extends FederatedMessage {
    // Sent from Client to Server
    double trainingTime; // Local training and processing time
    double accuracy;     // Simulated accuracy on the validation set (for Robust Aggregation)
}